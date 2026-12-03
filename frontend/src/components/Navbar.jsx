import { Menu, Sparkles, Radio } from "lucide-react";

export default function Navbar({ title, toggleSidebar, onNavigate }) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button className="menu-button" onClick={toggleSidebar} aria-label="Toggle navigation sidebar">
          <Menu size={20} />
        </button>

        <div>
          <h1>{title}</h1>
          <p>CareerConnect AI · Bilingual Placement Command Center</p>
        </div>
      </div>

      <div className="topbar-right">
        <button
          className="secondary-button"
          onClick={() => onNavigate?.("System Health")}
          title="Inspect backend & provider health"
        >
          <Radio size={15} className="pulse-icon" />
          <span>System Status</span>
        </button>

        <button
          className="primary-button"
          onClick={() => onNavigate?.("Voice Assistant")}
        >
          <Sparkles size={15} />
          <span>Launch Voice AI</span>
        </button>
      </div>
    </header>
  );
}
