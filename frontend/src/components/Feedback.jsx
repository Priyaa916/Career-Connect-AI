export function Loading({ rows = 4 }) {
  return (
    <div className="skeleton-stack" role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, idx) => (
        <div key={idx} className="skeleton-line" />
      ))}
    </div>
  );
}

export function ErrorMessage({ message }) {
  return (
    <div className="error-message" role="alert">
      {message || "Something went wrong. Please try again."}
    </div>
  );
}

export function EmptyMessage({ message = "No records found." }) {
  return <div className="feedback">{message}</div>;
}
