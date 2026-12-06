/**
 * frappe.client.get_list can return `[{ name }]` rows even when `pluck` is
 * asked for. Joining those rows gave "[object Object]" in the options (FB-28).
 */
export function topicNames(rows: unknown): string[] {
    if (!Array.isArray(rows)) return [];
    return rows
        .map((row) => (typeof row === "string" ? row : (row as { name?: string } | null)?.name))
        .filter((name): name is string => typeof name === "string" && name !== "");
}
