import {
  LayoutDashboard,
  Users,
  BriefcaseBusiness,
  Megaphone,
  Phone,
  BarChart3,
  Bot,
  GraduationCap,
  Activity,
} from "lucide-react";

const navigation = [
  { name: "Overview", icon: LayoutDashboard },
  { name: "Voice Assistant", icon: Bot },
  { name: "Students", icon: Users },
  { name: "Placements", icon: BriefcaseBusiness },
  { name: "Campaigns", icon: Megaphone },
  { name: "Call Logs", icon: Phone },
  { name: "Mock Interviews", icon: GraduationCap },
  { name: "Analytics", icon: BarChart3 },
  { name: "System Health", icon: Activity },
];

export default function Sidebar({ activePage, setActivePage }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon"><Bot size={25} /></div>
        <div>
          <h2>CareerConnect</h2>
          <span>AI PLACEMENT ASSISTANT</span>
        </div>
      </div>

      <p className="nav-heading">MAIN MENU</p>

      {navigation.map(({ name, icon: Icon }) => (
        <button
          key={name}
          className={`nav-item ${activePage === name ? "active" : ""}`}
          onClick={() => setActivePage(name)}
        >
          <Icon size={19} />
          <span>{name}</span>
        </button>
      ))}

      <div className="sidebar-bottom">
        <div className="profile">
          <div className="avatar">AD</div>
          <div>
            <strong>Administrator</strong>
            <span>Placement Team</span>
          </div>
        </div>
      </div>
    </aside>
  );
}