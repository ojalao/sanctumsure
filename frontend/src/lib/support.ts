export type Ticket = { id: string; reference: number; organisation: string | null; subject: string; category: string; category_label: string;
  priority: string; status: string; created_by: string | null; assigned_to: string | null; assigned_to_id: string | null;
  created_at: string; last_activity_at: string; resolved_at: string | null };
export const TICKET_STATUS: Record<string, string> = { open: "Open", waiting_on_customer: "Waiting for the customer", resolved: "Resolved", closed: "Closed" };
/** Status wording for the person reading: customers see "Waiting for your reply". */
export const statusLabel = (status: string, isSupport: boolean) =>
  !isSupport && status === "waiting_on_customer" ? "Waiting for your reply" : TICKET_STATUS[status] ?? status;
