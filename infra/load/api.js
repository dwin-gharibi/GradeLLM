
import http from "k6/http";
import { check, group, sleep } from "k6";
import { Rate, Trend } from "k6/metrics";

const BASE = __ENV.BASE_URL || "http://127.0.0.1:8000";
const KEY = __ENV.API_KEY || "";

const errors = new Rate("gradellm_errors");
const listLatency = new Trend("gradellm_run_list_ms", true);

export const options = {
  scenarios: {
    browsing: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: "30s", target: 20 },
        { duration: "2m", target: 20 },
        { duration: "30s", target: 0 },
      ],
      gracefulRampDown: "10s",
      tags: { scenario: "browsing" },
    },
    deadline: {
      executor: "ramping-arrival-rate",
      startTime: "3m",
      startRate: 10,
      timeUnit: "1s",
      preAllocatedVUs: 50,
      maxVUs: 400,
      stages: [
        { duration: "1m", target: 200 },
        { duration: "1m", target: 200 },
        { duration: "30s", target: 0 },
      ],
      tags: { scenario: "deadline" },
    },
  },
  thresholds: {
    "http_req_duration{scenario:browsing}": ["p(95)<500"],
    "http_req_duration{scenario:deadline}": ["p(95)<2000"],
    gradellm_errors: ["rate<0.01"],
    "http_req_failed{scenario:browsing}": ["rate<0.005"],
  },
};

const headers = {
  Authorization: `Bearer ${KEY}`,
  Accept: "application/json",
};

function get(path, name) {
  const response = http.get(`${BASE}${path}`, { headers, tags: { name } });
  const ok = check(response, {
    [`${name} is 2xx`]: (r) => r.status >= 200 && r.status < 300,
  });
  errors.add(!ok);
  return response;
}

export default function () {
  group("console", () => {
    get("/api/v1/analytics/", "analytics");
    get("/api/v1/stats/", "stats");
    get("/api/v1/review-queue/", "review-queue");

    const runs = get("/api/v1/runs/?limit=25", "run-list");
    listLatency.add(runs.timings.duration);

    if (runs.status === 200) {
      const body = runs.json();
      const first = body && body.results && body.results[0];
      if (first) {
        get(`/api/v1/runs/${first.id}/`, "run-detail");
        get(`/api/v1/runs/${first.id}/timeline/`, "run-timeline");
        get(`/api/v1/runs/${first.id}/report/`, "run-report");
      }
    }
  });

  sleep(Math.random() * 2 + 1);
}
