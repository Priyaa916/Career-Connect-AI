import { useEffect, useState } from "react";
import { callAPI } from "../services/api";
import { Loading, ErrorMessage, EmptyMessage } from "../components/Feedback";

export default function CallLogs() {
  const [calls, setCalls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedCall, setSelectedCall] = useState(null);
  const [retryInfo, setRetryInfo] = useState(null);
  const [search, setSearch] = useState("");
  const [callTypeFilter, setCallTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  async function loadCalls() {
    try {
      setLoading(true);
      const params = { limit: 100 };
      if (search.trim()) params.q = search.trim();
      if (callTypeFilter) params.call_type = callTypeFilter;
      if (statusFilter) params.status = statusFilter;

      const response = await callAPI.getAll(params);
      setCalls(response.data.items || []);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to load call history.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    const params = { limit: 100 };
    if (callTypeFilter) params.call_type = callTypeFilter;
    if (statusFilter) params.status = statusFilter;

    callAPI
      .getAll(params)
      .then((response) => {
        if (!active) return;
        setCalls(response.data.items || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to load call history.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [callTypeFilter, statusFilter]);

  async function viewCallDetail(id) {
    try {
      const [detailRes, retryRes] = await Promise.all([
        callAPI.getById(id),
        callAPI.getRetries(id),
      ]);
      setSelectedCall(detailRes.data);
      setRetryInfo(retryRes.data);
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to load call details.");
    }
  }

  return (
    <div className="page-section">
      <div className="page-actions">
        <h2>Call History & Traceability</h2>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <input
            className="form-control"
            placeholder="Search call ID, SID, student, phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="form-control"
            value={callTypeFilter}
            onChange={(e) => setCallTypeFilter(e.target.value)}
          >
            <option value="">All Types</option>
            <option value="inbound">Inbound</option>
            <option value="outbound">Outbound</option>
          </select>
          <select
            className="form-control"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="in-progress">In Progress</option>
            <option value="queued">Queued</option>
            <option value="failed">Failed</option>
            <option value="busy">Busy</option>
            <option value="no-answer">No Answer</option>
          </select>
          <button className="primary-button" onClick={loadCalls}>Search</button>
        </div>
      </div>

      {selectedCall && (
        <div className="form-card">
          <div className="page-actions">
            <h3>Call Trace: {selectedCall.call_id}</h3>
            <button className="danger-button" onClick={() => { setSelectedCall(null); setRetryInfo(null); }}>
              Close
            </button>
          </div>
          <p>
            <strong>Twilio SID:</strong> {selectedCall.twilio_call_sid || "-"} |{" "}
            <strong>Student:</strong> {selectedCall.student_id || "Unknown"} (Verified: {selectedCall.caller_verified ? "Yes" : "No"}) |{" "}
            <strong>Language:</strong> {selectedCall.language_used} |{" "}
            <strong>Outcome:</strong> {selectedCall.outcome}
          </p>
          <p style={{ marginTop: 6 }}>
            <strong>Latencies (ms):</strong> STT {selectedCall.stt_latency_ms ?? "-"} | Gemini {selectedCall.gemini_latency_ms ?? "-"} | TTS {selectedCall.tts_latency_ms ?? "-"} | Total {selectedCall.total_processing_ms ?? "-"}
          </p>
          {selectedCall.error_details && (
            <p className="voice-error" style={{ marginTop: 8 }}>
              <strong>Error:</strong> {selectedCall.error_details}
            </p>
          )}
          <div style={{ marginTop: 12 }}>
            <h4>Conversation Transcript</h4>
            {(selectedCall.transcript || []).length === 0 ? (
              <p>No transcript turns recorded.</p>
            ) : (
              (selectedCall.transcript || []).map((turn, idx) => (
                <div
                  key={idx}
                  className={`chat-message ${turn.speaker === "assistant" ? "assistant" : "user"}`}
                  style={{ flexDirection: "column", gap: 4, marginTop: 8, padding: 12 }}
                >
                  <strong>{turn.speaker === "assistant" ? "CareerConnect AI" : "Caller"} ({turn.language})</strong>
                  <p>{turn.text}</p>
                </div>
              ))
            )}
          </div>
          {retryInfo?.retry_history?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <h4>Retry History</h4>
              <pre className="transcript-box">{JSON.stringify(retryInfo.retry_history, null, 2)}</pre>
            </div>
          )}
        </div>
      )}

      {loading ? <Loading /> : error ? <ErrorMessage message={error} /> : (
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Call ID</th>
                <th>Student ID</th>
                <th>Phone</th>
                <th>Type</th>
                <th>Language</th>
                <th>Status</th>
                <th>Outcome</th>
                <th>Duration</th>
                <th>Inspect</th>
              </tr>
            </thead>
            <tbody>
              {calls.map((call) => (
                <tr key={call.call_id}>
                  <td>{call.call_id}</td>
                  <td>{call.student_id || "-"}</td>
                  <td>{call.phone_number || "-"}</td>
                  <td>{call.call_type}</td>
                  <td>{call.language_used || "-"}</td>
                  <td>{call.status}</td>
                  <td>{call.outcome}</td>
                  <td>{call.duration_seconds ?? "-"} sec</td>
                  <td>
                    <button className="secondary-button" onClick={() => viewCallDetail(call.call_id)}>
                      Transcript
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {calls.length === 0 && <EmptyMessage message="No call logs found." />}
        </div>
      )}
    </div>
  );
}
