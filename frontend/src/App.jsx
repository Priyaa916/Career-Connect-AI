import { useState } from "react";

import Sidebar from "./components/Sidebar";
import Navbar from "./components/Navbar";

import Dashboard from "./pages/Dashboard";
import Students from "./pages/Students";
import Placements from "./pages/Placements";
import Campaigns from "./pages/Campaigns";
import CallLogs from "./pages/CallLogs";
import Analytics from "./pages/Analytics";
import VoiceAssistant from "./pages/VoiceAssistant";
import MockInterviews from "./pages/MockInterviews";
import SystemHealth from "./pages/SystemHealth";

import "./App.css";

const pages = {
  Overview: Dashboard,
  "Voice Assistant": VoiceAssistant,
  Students,
  Placements,
  Campaigns,
  "Call Logs": CallLogs,
  "Mock Interviews": MockInterviews,
  Analytics,
  "System Health": SystemHealth,
};

export default function App() {
  const [activePage, setActivePage] = useState("Overview");
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const ActiveComponent = pages[activePage] || Dashboard;

  return (
    <div className="app-container">
      <div className="ambient-orb orb-1" aria-hidden="true" />
      <div className="ambient-orb orb-2" aria-hidden="true" />

      <div className={sidebarOpen ? "sidebar-wrap" : "sidebar-wrap sidebar-hidden"}>
        <Sidebar
          activePage={activePage}
          setActivePage={setActivePage}
        />
      </div>

      <main className="main-content">
        <Navbar
          title={activePage}
          toggleSidebar={() => setSidebarOpen((prev) => !prev)}
          onNavigate={setActivePage}
        />

        <section className="dashboard-content page-fade" key={activePage}>
          <ActiveComponent onNavigate={setActivePage} />
        </section>
      </main>
    </div>
  );
}
