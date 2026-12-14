// Conservative whole-frame rejection for the existing handwheel sampler.
// Return true ONLY if every possible circle fails a necessary condition.
// Unresolved boxes (including exhausted work budget) use the original search.
#include <algorithm>
#include <cmath>
#include <pybind11/numpy.h>

namespace py = pybind11;

namespace {
struct Interval {
    double lo, hi;
    double width() const { return hi - lo; }
};

struct Bounds {
    const int* sums;
    int width, height;
    int left, top, right, bottom;
    const double* offsets;
    int remaining = 12000;

    // Bound all np.rint(center + (fraction * radius) * direction)
    // results. Include BOTH tie outcomes, with slack far above float64
    // roundoff for this <= 640x480 domain. Never round a candidate itself.
    static int pixel(double value) { return static_cast<int>(std::floor(value + 0.5)); }

    bool possible(Interval x, Interval y, Interval r, double dx, double dy) const {
        constexpr double slack = 1e-6;
        const int y0 = std::max(top, pixel(y.lo + dy * (dy < 0 ? r.hi : r.lo) - slack));
        const int y1 = std::min(bottom, pixel(y.hi + dy * (dy < 0 ? r.lo : r.hi) + slack));
        if (y0 > y1) return false;
        const int x0 = std::max(left, pixel(x.lo + dx * (dx < 0 ? r.hi : r.lo) - slack));
        const int x1 = std::min(right, pixel(x.hi + dx * (dx < 0 ? r.lo : r.hi) + slack));
        if (x0 > x1) return false;
        const int* a = sums + y0 * (width + 1);
        const int* b = sums + (y1 + 1) * (width + 1);
        return b[x1+1] - b[x0] > a[x1+1] - a[x0];
    }

    bool excluded(Interval x, Interval y, Interval r) {
        // The entire rim, including the four cardinal samples at 1.03r,
        // must be in frame. The interior must touch the red bounding box.
        const double pad = 1.03 * r.lo;
        const double reach = 0.75 * r.hi;
        x.lo = std::max({x.lo, pad - 0.500001, left - reach - 0.500001});
        y.lo = std::max({y.lo, pad - 0.500001, top - reach - 0.500001});
        x.hi = std::min({x.hi, width - 0.499999 - pad, right + reach + 0.500001});
        y.hi = std::min({y.hi, height - 0.499999 - pad, bottom + reach + 0.500001});
        if (x.lo > x.hi || y.lo > y.hi) return true;
        if (--remaining < 0) return false;

        int hits = 0, angles = 0;
        for (int i = 0; i < 72; ++i) {
            int count = 0;
            for (int j = 0; j < 7; ++j) {
                const double* p = offsets + 2 * (7 * i + j);
                count += possible(x, y, r, p[0], p[1]);
            }
            hits += count;
            angles += count >= 4;
        }
        // interior.mean() >= .15 requires 76/504. Each retained hole
        // needs > .45 of seven samples and holes.mean() must exceed .15.
        if (hits < 76 || angles < 11) return true;

        const double span = std::max({x.width(), y.width(), r.width()});
        if (span <= 0.25) return false;
        if (span == x.width()) {
            const double m = (x.lo + x.hi) / 2;
            return excluded({x.lo, m}, y, r) && excluded({m, x.hi}, y, r);
        }
        if (span == y.width()) {
            const double m = (y.lo + y.hi) / 2;
            return excluded(x, {y.lo, m}, r) && excluded(x, {m, y.hi}, r);
        }
        const double m = (r.lo + r.hi) / 2;
        return excluded(x, y, {r.lo, m}) && excluded(x, y, {m, r.hi});
    }
};

using Integral = py::array_t<int, py::array::c_style>;
using Pattern = py::array_t<double, py::array::c_style>;

bool excludes(const Integral& sums, const Pattern& pattern, int x, int y, int w, int h) {
    if (sums.ndim() != 2 || sums.shape(0) > 481 || sums.shape(1) > 641 ||
            pattern.ndim() != 3 || pattern.shape(0) != 72 || pattern.shape(1) != 7 ||
            pattern.shape(2) != 2) return false;
    const int width = sums.shape(1) - 1, height = sums.shape(0) - 1;
    if (x < 0 || y < 0 || w <= 0 || h <= 0 || w > width - x || h > height - y)
        return false;
    for (const double* p = pattern.data(); p < pattern.data() + pattern.size(); ++p)
        if (!(std::abs(*p) <= 0.750001)) return false;
    Bounds bounds{sums.data(), width, height, x, y, x+w-1, y+h-1, pattern.data()};
    py::gil_scoped_release unlock;
    // The configured 35..160 px interval includes every refinement.
    // Widen the lower end for OpenCV's 1.2 px Hough radius bins.
    return bounds.excluded({0., double(width)}, {0., double(height)}, {33., 162.});
}
}  // namespace

PYBIND11_MODULE(_wheel_bound, m) {
    m.def("excludes", &excludes, py::arg("sums").noconvert(), py::arg("pattern").noconvert(),
          py::arg("x"), py::arg("y"), py::arg("w"), py::arg("h"));
}
