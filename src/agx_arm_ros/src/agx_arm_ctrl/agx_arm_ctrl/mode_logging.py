"""Optional shared startup logging until the Phase 7 common-package migration."""


def log_startup(logger):
    """Log the shared mode without changing any driver parameter or guard."""
    try:
        from agx_studio_common.mode import load_ros_mode
    except ImportError:
        from rclpy.logging import LoggingSeverity

        logger.set_level(LoggingSeverity.INFO)
        logger.error("shared mode reader unavailable; mode=production log_level=info")
        return
    load_ros_mode(logger, strict=False)
