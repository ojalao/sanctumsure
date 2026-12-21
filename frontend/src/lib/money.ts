export const gbp = (pence: number | null | undefined) =>
  pence == null ? "—" : (pence / 100).toLocaleString("en-GB", { style: "currency", currency: "GBP" });
export const day = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "—";
export const LIMIT_LABEL: Record<string, string> = {
  users: "People", churches: "Churches", storage_mb: "Document storage (MB)",
  ai_documents_per_month: "AI document readings this month", ai_questions_per_month: "AI answers this month",
};
export const STATUS_LABEL: Record<string, string> = {
  trialing: "Free trial", active: "Active", past_due: "Payment overdue", cancelled: "Cancelled",
  incomplete: "Payment not completed", expired: "Ended", none: "No plan",
};
