/**
 * A panel of the overview that could not be read, said in one quiet line with the server's own
 * reason. The overview repeats what other screens show whole, so a refusal here is not an alert:
 * the screen that owns the record raises it, with its details and a way to read it again.
 */
export function Unread({
  title,
  refusal,
}: {
  readonly title: string;
  readonly refusal: { readonly error: string };
}) {
  return (
    <p className="pg-panel-empty">
      {title}: {refusal.error}
    </p>
  );
}
