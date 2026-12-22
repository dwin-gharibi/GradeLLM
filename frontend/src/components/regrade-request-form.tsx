"use client";

import { useState, type FormEvent } from "react";

type RegradeRequestFormProps = {
  participantToken: string;
  submissionId: string;
  criterionKey?: string;
};

export function RegradeRequestForm({
  participantToken,
  submissionId,
  criterionKey,
}: RegradeRequestFormProps) {
  const [reason, setReason] = useState("");
  const [status, setStatus] = useState<"idle" | "submitting" | "submitted" | "error">("idle");
  const [message, setMessage] = useState<string>("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = reason.trim();
    if (trimmed.length < 10) {
      setStatus("error");
      setMessage("Please provide at least 10 characters explaining your regrade request.");
      return;
    }

    setStatus("submitting");
    setMessage("");
    try {
      const response = await fetch(`/api/participants/${encodeURIComponent(participantToken)}/regrades/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          submission_id: submissionId,
          criterion_key: criterionKey ?? null,
          reason: trimmed,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setStatus("error");
        setMessage(data.detail || "Unable to submit regrade request. Please try again later.");
        return;
      }
      setStatus("submitted");
      setMessage("Your regrade request has been recorded and is pending review.");
      setReason("");
    } catch {
      setStatus("error");
      setMessage("Network error while submitting your regrade request.");
    }
  }

  return (
    <form onSubmit={handleSubmit} aria-label="Request a regrade">
      <label htmlFor={`regrade-reason-${submissionId}`}>
        Request a regrade
      </label>
      <textarea
        id={`regrade-reason-${submissionId}`}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        minLength={10}
        maxLength={2000}
        rows={3}
        placeholder="Explain why this criterion or score should be reviewed..."
        required
      />
      <button type="submit" disabled={status === "submitting"}>
        {status === "submitting" ? "Submitting..." : "Submit regrade request"}
      </button>
      {message && (
        <p role={status === "error" ? "alert" : "status"}>
          {message}
        </p>
      )}
    </form>
  );
}
