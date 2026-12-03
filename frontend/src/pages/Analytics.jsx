import { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
} from "recharts";

import { callAPI } from "../services/api";
import { Loading, ErrorMessage } from "../components/Feedback";

export default function Analytics() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    callAPI.getSummary()
      .then((response) => setData(response.data))
      .catch((err) => setError(err.response?.data?.detail || "Unable to load analytics."))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <Loading />;
  if (error) return <ErrorMessage message={error} />;

  const chartData = [
    { name: "Inbound", value: data.inbound_calls || 0 },
    { name: "Outbound", value: data.outbound_calls || 0 },
  ];

  const resultData = [
    { name: "Successful", value: data.successful_calls || 0 },
    { name: "Failed", value: data.failed_calls || 0 },
    { name: "Callbacks", value: data.callback_requested_calls || 0 },
  ];

  const latencyData = [
    { name: "STT", latency: data.avg_stt_latency_ms || 0 },
    { name: "Gemini", latency: data.avg_gemini_latency_ms || 0 },
    { name: "TTS", latency: data.avg_tts_latency_ms || 0 },
    { name: "Total", latency: data.avg_total_processing_ms || 0 },
  ];

  return (
    <div className="analytics-grid">
      <div className="chart-card">
        <h3>Inbound vs Outbound Calls</h3>
        <ResponsiveContainer width="100%" height={280}>
          <PieChart>
            <Pie data={chartData} dataKey="value" nameKey="name"
              cx="50%" cy="50%" outerRadius={90} label>
              <Cell fill="#6366f1" />
              <Cell fill="#10b981" />
            </Pie>
            <Tooltip />
            <Legend />
          </PieChart>
        </ResponsiveContainer>
      </div>

      <div className="chart-card">
        <h3>Call Outcomes & Callbacks</h3>
        <ResponsiveContainer width="100%" height={280}>
          <PieChart>
            <Pie data={resultData} dataKey="value" nameKey="name"
              cx="50%" cy="50%" outerRadius={90} label>
              <Cell fill="#10b981" />
              <Cell fill="#ef4444" />
              <Cell fill="#f59e0b" />
            </Pie>
            <Tooltip />
            <Legend />
          </PieChart>
        </ResponsiveContainer>
      </div>

      <div className="chart-card chart-wide">
        <h3>Average Stage Processing Latency (ms)</h3>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={latencyData}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
            <XAxis dataKey="name" stroke="#94a3b8" />
            <YAxis stroke="#94a3b8" />
            <Tooltip
              contentStyle={{
                background: "#0f172a",
                border: "1px solid rgba(148,163,184,0.25)",
                borderRadius: "10px",
                color: "#f8fafc",
              }}
            />
            <Bar dataKey="latency" fill="#8b5cf6" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
