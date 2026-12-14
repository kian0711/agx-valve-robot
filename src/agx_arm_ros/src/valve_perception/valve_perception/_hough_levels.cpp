// Optional fast path for OpenCV 4.5.4 HOUGH_GRADIENT on the Jetson.
// Model: https://github.com/opencv/opencv/blob/4.5.4/modules/imgproc/src/hough.cpp
// No state or candidate list is shared between images.
#include <cmath>
#include <cstring>
#include <vector>
#include <opencv2/imgproc.hpp>
#include <pybind11/numpy.h>

namespace py = pybind11;

namespace {
constexpr float spacing = 1.2f;
constexpr int first_radius = 35;
constexpr int last_radius = 160;
constexpr int last_vote = 25;

// The fourth component returned by OpenCV counts radial support, not
// centre votes. Recover the second independent gate on the same grid.
cv::Mat1i centre_votes(const cv::Mat& gray) {
    cv::Mat dx, dy, edge;
    cv::Sobel(gray, dx, CV_16S, 1, 0, 3, 1, 0, cv::BORDER_REPLICATE);
    cv::Sobel(gray, dy, CV_16S, 0, 1, 3, 1, 0, cv::BORDER_REPLICATE);
    cv::Canny(dx, dy, edge, 50, 100);
    constexpr float inv = 1.f / spacing;
    constexpr int unit = 1024;
    cv::Mat1i counts(cvCeil(gray.rows * inv), cvCeil(gray.cols * inv), 0);
    std::vector<cv::Point> pixels;
    cv::findNonZero(edge, pixels);
    for (auto p : pixels) {
        const float gx = dx.at<short>(p), gy = dy.at<short>(p);
        const float length = std::sqrt(gx * gx + gy * gy);
        if (length < 1.f) continue;
        const cv::Point step(cvRound(gx * inv * unit / length),
                             cvRound(gy * inv * unit / length));
        const cv::Point origin(cvRound(p.x * inv * unit), cvRound(p.y * inv * unit));
        for (int direction : {-1, 1}) {
            cv::Point point = origin + step * (direction * first_radius);
            const cv::Point change = step * direction;
            for (int r = first_radius; r <= last_radius; ++r, point += change) {
                if (point.x < 0 || point.y < 0) break;
                const int x = point.x / unit, y = point.y / unit;
                if (x >= counts.cols || y >= counts.rows) break;
                ++counts(y, x);
            }
        }
    }
    return counts;
}

using Image = py::array_t<unsigned char, py::array::c_style>;

py::object vote_levels(const Image& image, int check_vote) {
    if (check_vote < 45 || check_vote > 70 || check_vote % 5 != 0) return py::none();
    if (image.ndim() != 2 || image.shape(0) < 1 || image.shape(0) > 480 ||
            image.shape(1) < 1 || image.shape(1) > 640 ||
            cv::getVersionString() != "4.5.4" || cv::getNumThreads() != 1)
        return py::none();
    const cv::Mat gray(static_cast<int>(image.shape(0)), static_cast<int>(image.shape(1)),
                       CV_8U, const_cast<unsigned char*>(image.data()));
    const int distance = std::max(30, std::min(gray.rows, gray.cols) / 10);
    std::vector<cv::Vec4f> all;
    // The grid spacing exceeds 1 px. A 1 px distance therefore preserves
    // every maximum and its OpenCV sort order before distance suppression.
    cv::Mat1i votes;
    {
        py::gil_scoped_release unlock;
        cv::HoughCircles(gray, all, cv::HOUGH_GRADIENT, spacing, 1, 100, last_vote,
                         first_radius, last_radius);
        if (!all.empty()) votes = centre_votes(gray);
    }
    if (all.empty()) return py::none();
    std::vector<int> limits;
    limits.reserve(all.size());
    for (const auto& circle : all) {
        const int x = cvRound(circle[0] / spacing - 0.5f);
        const int y = cvRound(circle[1] / spacing - 0.5f);
        if (x < 0 || y < 0 || x >= votes.cols || y >= votes.rows ||
                votes(y, x) <= last_vote || circle[3] <= last_vote)
            return py::none();
        limits.push_back(std::min(votes(y, x), static_cast<int>(circle[3])));
    }
    py::list result;
    for (int threshold = check_vote; threshold >= last_vote; threshold -= 5) {
        // Suppression must restart at each level. A newly eligible higher
        // priority circle may displace a previously selected neighbour.
        std::vector<cv::Vec3f> kept;
        for (size_t i = 0; i < all.size(); ++i) {
            if (limits[i] <= threshold) continue;
            const auto& c = all[i];
            bool separated = true;
            for (const auto& other : kept) {
                const float dx = c[0] - other[0], dy = c[1] - other[1];
                if (dx * dx + dy * dy < distance * distance) {
                    separated = false;
                    break;
                }
            }
            if (separated) kept.emplace_back(c[0], c[1], c[2]);
        }
        py::array_t<float> rows({static_cast<int>(kept.size()), 3});
        if (!kept.empty())
            std::memcpy(rows.mutable_data(), kept.data(), kept.size() * sizeof(cv::Vec3f));
        result.append(rows);
    }
    return result;
}
}  // namespace

PYBIND11_MODULE(_hough_levels, module) {
    module.attr("opencv_build") = cv::getBuildInformation();
    module.def("vote_levels", &vote_levels, py::arg("image").noconvert(),
               py::arg("check_vote") = 45);
}
