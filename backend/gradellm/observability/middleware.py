from __future__ import annotations

import time

from django.conf import settings
from django.http import HttpResponseNotFound

from gradellm.observability import logging as obs_logging
from gradellm.observability import metrics

RESPONSE_HEADER = "X-Request-ID"


class MetricsListenerMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        port = settings.GRADELLM.get("METRICS_PORT")
        if port:
            on_listener = request.META.get("SERVER_PORT") == port
            is_scrape = request.path_info == "/api/v1/metrics"
            if on_listener != is_scrape:
                return HttpResponseNotFound()
        return self.get_response(request)


class ObservabilityMiddleware:
    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.META.get(obs_logging.REQUEST_ID_HEADER) or (
            obs_logging.new_request_id()
        )
        request.request_id = request_id

        obs_logging.clear()
        obs_logging.bind(request_id=request_id, path=request.path, method=request.method)

        started = time.perf_counter()
        metrics.http_in_flight.inc()
        try:
            response = self.get_response(request)
        except Exception:
            metrics.http_requests.labels(
                method=request.method, route=self._route(request), status="500"
            ).inc()
            raise
        finally:
            request.META["gradellm.route"] = self._route(request)
            metrics.http_in_flight.dec()
            duration = time.perf_counter() - started
            metrics.http_duration.labels(
                method=request.method, route=self._route(request)
            ).observe(duration)

        metrics.http_requests.labels(
            method=request.method,
            route=self._route(request),
            status=str(response.status_code),
        ).inc()
        response[RESPONSE_HEADER] = request_id
        return response

    @staticmethod
    def _route(request) -> str:
        match = getattr(request, "resolver_match", None)
        if match is not None and match.route:
            return match.route
        return "<unmatched>"
