export default function StatCard({ title, value, subtitle, icon: Icon, accent = "#8b5cf6", onClick }) {
  const Component = onClick ? "button" : "div";
  return (
    <Component
      type={onClick ? "button" : undefined}
      className={`stat-card ${onClick ? "stat-card-clickable" : ""}`}
      onClick={onClick}
    >
      <div className="stat-card-text">
        <p className="stat-title">{title}</p>
        <h2 className="stat-value">{value ?? 0}</h2>
        {subtitle && <span className="stat-subtitle">{subtitle}</span>}
      </div>

      <div className="stat-icon" style={{ background: `${accent}22`, color: accent, borderColor: `${accent}44` }}>
        <Icon size={22} />
      </div>
    </Component>
  );
}
