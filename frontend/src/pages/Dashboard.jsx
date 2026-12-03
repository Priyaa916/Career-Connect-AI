import { useEffect, useState } from "react";
import {
  Users,
  BriefcaseBusiness,
  Megaphone,
  Phone,
  CheckCircle,
  XCircle,
  ArrowRight,
  Bot,
  Activity,
} from "lucide-react";

import { studentAPI, placementAPI, campaignAPI, callAPI, healthAPI } from "../services/api";
import StatCard from "../components/StatCard";
import { Loading, ErrorMessage } from "../components/Feedback";

export default function Dashboard({ onNavigate }) {
  const [stats, setStats] = useState({
    students: 0,
    placements: 0,
    campaigns: 0,
    calls: 0,
    successful: 0,
    failed: 0,
  });
  const [upcomingDrives, setUpcomingDrives] = useState([]);
  const [recentCampaigns, setRecentCampaigns] = useState([]);
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      studentAPI.getAll({ limit: 1 }),
      placementAPI.getAll({ upcoming_only: true, limit: 5 }),
      campaignAPI.getAll({ limit: 4 }),
      callAPI.getSummary(),
      healthAPI.getSystemHealth(),
    ])
      .then(([stuRes, plcRes, campRes, sumRes, healthRes]) => {
        if (!active) return;
        const summary = sumRes.data || {};
        setStats({
          students: stuRes.data.total ?? 0,
          placements: plcRes.data.total ?? 0,
          campaigns: campRes.data?.length ?? 0,
          calls: summary.total_calls ?? 0,
          successful: summary.successful_calls ?? 0,
          failed: summary.failed_calls ?? 0,
        });
        setUpcomingDrives(plcRes.data.items || []);
        setRecentCampaigns(campRes.data || []);
        setHealth(healthRes.data);
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err.response?.data?.detail || "Unable to load dashboard data. Verify the FastAPI server is running.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <Loading rows={5} />;
  if (error) return <ErrorMessage message={error} />;

  const integrations = health?.integrations || {};

  return (
    <div className="page-section">
      <div className="welcome-card">
        <div className="welcome-content">
          <span className="welcome-label">CAREERCONNECT AI · LIVE WORKSPACE</span>
          <h2>Intelligent Bilingual Placement Assistant</h2>
          <p>
            Real-time student guidance, dynamic placement database retrieval, and automated
            inbound & outbound voice operations in English, Hindi, and Hinglish.
          </p>
        </div>

        <div className="welcome-actions">
          <button className="primary-button" onClick={() => onNavigate?.("Voice Assistant")}>
            <Bot size={16} />
            <span>Open Voice Assistant</span>
            <ArrowRight size={15} />
          </button>
          <button className="secondary-button" onClick={() => onNavigate?.("Campaigns")}>
            <Megaphone size={16} />
            <span>Manage Campaigns</span>
          </button>
        </div>
      </div>

      <div className="stats-grid">
        <StatCard
          title="Total Students"
          value={stats.students}
          subtitle="Registered profiles"
          icon={Users}
          accent="#8b5cf6"
          onClick={() => onNavigate?.("Students")}
        />
        <StatCard
          title="Placement Drives"
          value={stats.placements}
          subtitle="Upcoming & open"
          icon={BriefcaseBusiness}
          accent="#06b6d4"
          onClick={() => onNavigate?.("Placements")}
        />
        <StatCard
          title="Campaigns"
          value={stats.campaigns}
          subtitle="Batch outbound runs"
          icon={Megaphone}
          accent="#f59e0b"
          onClick={() => onNavigate?.("Campaigns")}
        />
        <StatCard
          title="Total Calls"
          value={stats.calls}
          subtitle="Inbound & outbound"
          icon={Phone}
          accent="#3b82f6"
          onClick={() => onNavigate?.("Call Logs")}
        />
        <StatCard
          title="Successful Calls"
          value={stats.successful}
          subtitle="Completed interactions"
          icon={CheckCircle}
          accent="#10b981"
          onClick={() => onNavigate?.("Analytics")}
        />
        <StatCard
          title="Failed Calls"
          value={stats.failed}
          subtitle="Tracked for retry"
          icon={XCircle}
          accent="#ef4444"
          onClick={() => onNavigate?.("Call Logs")}
        />
      </div>

      <div className="dashboard-split">
        <div className="glass-card">
          <div className="card-header-row">
            <h3>Upcoming Placement Drives</h3>
            <button className="link-button" onClick={() => onNavigate?.("Placements")}>
              View all <ArrowRight size={14} />
            </button>
          </div>
          {upcomingDrives.length === 0 ? (
            <p className="muted-copy">No upcoming placement drives found.</p>
          ) : (
            <div className="mini-list">
              {upcomingDrives.map((drive) => (
                <div key={drive.drive_code} className="mini-list-row">
                  <div>
                    <strong>{drive.company_name}</strong>
                    <p>{drive.job_role} · Min CGPA {drive.min_cgpa}</p>
                  </div>
                  <div className="mini-list-right">
                    <span className="pill pill-cyan">{drive.salary_package}</span>
                    <small>Deadline: {drive.application_deadline}</small>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="glass-card">
          <div className="card-header-row">
            <h3>Campaign Progress & Provider Health</h3>
            <button className="link-button" onClick={() => onNavigate?.("System Health")}>
              <Activity size={14} /> Details
            </button>
          </div>

          <div className="health-pills-row">
            <span className={`pill ${health?.database === "healthy" ? "pill-emerald" : "pill-rose"}`}>
              DB: {health?.database || "unknown"}
            </span>
            <span className={`pill ${integrations.gemini === "configured" ? "pill-emerald" : "pill-amber"}`}>
              Gemini: {integrations.gemini || "fallback"}
            </span>
            <span className={`pill ${integrations.sarvam === "configured" ? "pill-emerald" : "pill-amber"}`}>
              Sarvam: {integrations.sarvam || "not_configured"}
            </span>
            <span className={`pill ${integrations.twilio === "configured" ? "pill-emerald" : "pill-amber"}`}>
              Twilio: {integrations.twilio || "not_configured"}
            </span>
          </div>

          {recentCampaigns.length === 0 ? (
            <p className="muted-copy" style={{ marginTop: 14 }}>
              No campaigns created yet. Launch one from Campaigns.
            </p>
          ) : (
            <div className="mini-list" style={{ marginTop: 14 }}>
              {recentCampaigns.map((camp) => {
                const done = (camp.completed_count || 0) + (camp.failed_count || 0) + (camp.cancelled_count || 0);
                const pct = camp.total_recipients ? Math.round((done / camp.total_recipients) * 100) : 0;
                return (
                  <div key={camp.campaign_id} className="campaign-progress-item">
                    <div className="card-header-row">
                      <strong>{camp.name}</strong>
                      <span className="pill">{camp.status} · {pct}%</span>
                    </div>
                    <div className="progress-track">
                      <div className="progress-fill" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
