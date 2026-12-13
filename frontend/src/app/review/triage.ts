import type { ReviewItem } from "@/lib/api";

const orders = ["confidence", "oldest", "newest", "score"];
export function readOrder(value: unknown) {
  return typeof value === "string" && orders.includes(value)
    ? value
    : "confidence";
}

function score(item: ReviewItem) {
  return item.max_points > 0 ? item.points / item.max_points : Infinity;
}

export function triage(
  data: ReviewItem[],
  query: string,
  rubric: string,
  order: string,
) {
  const term = query.trim().toLowerCase();
  return data
    .filter((row) => {
      if (rubric && row.rubric !== rubric) return false;
      return (
        !term ||
        [row.learner, row.rubric, row.run_id, ...row.reasons].some((field) =>
          field.toLowerCase().includes(term),
        )
      );
    })
    .sort((left, right) => {
      if (order === "score") return score(left) - score(right);
      if (order === "oldest")
        return Date.parse(left.created_at) - Date.parse(right.created_at);
      if (order === "newest")
        return Date.parse(right.created_at) - Date.parse(left.created_at);
      return left.confidence - right.confidence;
    });
}
