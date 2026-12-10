"""Monitoring: local logs always; Application Insights traces too when APPLICATIONINSIGHTS_CONNECTION_STRING is set."""
import logging

log = logging.getLogger("fitout")
mode = "local"  # "appinsights" once configured; shown by /health


def setup_telemetry(connection_string: str) -> str:
    """Call before the FastAPI app is created (Azure Monitor instruments FastAPI on configure). Returns the mode."""
    global mode
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log.setLevel(logging.INFO)
    if not connection_string:
        mode = "local"
        return mode
    from azure.monitor.opentelemetry import configure_azure_monitor

    # Sends request traces/latency, and the "fitout" logs (extraction timing), to Application Insights.
    configure_azure_monitor(connection_string=connection_string, logger_name="fitout")
    mode = "appinsights"
    return mode
