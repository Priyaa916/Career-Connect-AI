import { useEffect, useState } from "react";
import { mockInterviewAPI } from "../services/api";
import { Loading, ErrorMessage, EmptyMessage } from "../components/Feedback";

export default function MockInterviews() {
  const [sessions, setSessions] = useState([]);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadSessions() {
    try {
      setLoading(true);
      const res = await mockInterviewAPI.getAll({ limit: 100 });
      setSessions(res.data || []);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to load mock interview sessions.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    mockInterviewAPI
      .getAll({ limit: 100 })
      .then((res) => {
        if (active) {
          setSessions(res.data || []);
          setError("");
        }
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to load mock interview sessions.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function viewSession(sessionId) {
    try {
      const res = await mockInterviewAPI.getById(sessionId);
      setSelected(res.data);
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to load session details.");
    }
  }

  return (
    <div className="page-section">
      <div className="page-actions">
        <h2>AI Mock Interview Sessions</h2>
        <button className="secondary-button" onClick={loadSessions}>Refresh</button>
      </div>

      {selected && (
        <div className="form-card">
          <div className="page-actions">
            <h3>{selected.job_role} — {selected.student_id || "Guest"} ({selected.status})</h3>
            <button className="danger-button" onClick={() => setSelected(null)}>Close</button>
          </div>
          <p>
            <strong>Overall Score:</strong> {selected.overall_score ?? "-"} / 10 |{" "}
            <strong>Tech:</strong> {selected.technical_knowledge_avg ?? "-"} |{" "}
            <strong>Comm:</strong> {selected.communication_avg ?? "-"} |{" "}
            <strong>Quality:</strong> {selected.answer_quality_avg ?? "-"}
          </p>
          {selected.final_summary && <p style={{ marginTop: 8 }}>{selected.final_summary}</p>}
          {selected.improvement_suggestions?.length > 0 && (
            <ul style={{ marginTop: 8, paddingLeft: 20 }}>
              {selected.improvement_suggestions.map((tip, idx) => (
                <li key={idx}>{tip}</li>
              ))}
            </ul>
          )}
          <div style={{ marginTop: 14 }}>
            {(selected.qa_history || []).map((turn) => (
              <div key={turn.question_number} className="chat-message assistant" style={{ flexDirection: "column", gap: 6 }}>
                <strong>Q{turn.question_number}: {turn.question}</strong>
                <p><strong>Answer:</strong> {turn.answer}</p>
                <p>
                  <strong>Scores:</strong> Tech {turn.technical_knowledge_score}/10, Comm {turn.communication_score}/10, Quality {turn.answer_quality_score}/10
                </p>
                <p><strong>Feedback:</strong> {turn.feedback} <em>({turn.improvement_tip})</em></p>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading ? <Loading /> : error ? <ErrorMessage message={error} /> : (
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Session ID</th>
                <th>Student ID</th>
                <th>Role</th>
                <th>Language</th>
                <th>Questions</th>
                <th>Overall Score</th>
                <th>Status</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.session_id}>
                  <td>{s.session_id}</td>
                  <td>{s.student_id || "Guest"}</td>
                  <td>{s.job_role}</td>
                  <td>{s.language}</td>
                  <td>{s.qa_history?.length || 0} / {s.max_questions}</td>
                  <td>{s.overall_score !== null && s.overall_score !== undefined ? `${s.overall_score}/10` : "-"}</td>
                  <td><span className={`badge badge-${s.status}`}>{s.status}</span></td>
                  <td>
                    <button className="secondary-button" onClick={() => viewSession(s.session_id)}>
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {sessions.length === 0 && <EmptyMessage message="No mock interview sessions recorded yet." />}
        </div>
      )}
    </div>
  );
}
