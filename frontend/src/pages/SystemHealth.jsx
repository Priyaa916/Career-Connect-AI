import { useEffect, useState } from "react";
import { healthAPI, campaignAPI } from "../services/api";
import { Loading, ErrorMessage } from "../components/Feedback";

export default function SystemHealth() {
  const [sysHealth, setSysHealth] = useState(null);
  const [voiceHealth, setVoiceHealth] = useState(null);
  const [twilioHealth, setTwilioHealth] = useState(null);
  const [workerHealth, setWorkerHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadHealth() {
    try {
      setLoading(true);
      const [sys, voice, twilio, worker] = await Promise.all([
        healthAPI.getSystemHealth(),
        healthAPI.getVoiceHealth(),
        healthAPI.getTwilioHealth(),
        campaignAPI.getWorkerHealth(),
      ]);
      setSysHealth(sys.data);
      setVoiceHealth(voice.data);
      setTwilioHealth(twilio.data);
      setWorkerHealth(worker.data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to fetch system health status.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      healthAPI.getSystemHealth(),
      healthAPI.getVoiceHealth(),
      healthAPI.getTwilioHealth(),
      campaignAPI.getWorkerHealth(),
    ])
      .then(([sys, voice, twilio, worker]) => {
        if (!active) return;
        setSysHealth(sys.data);
        setVoiceHealth(voice.data);
        setTwilioHealth(twilio.data);
        setWorkerHealth(worker.data);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to fetch system health status.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <Loading />;
  if (error) return <ErrorMessage message={error} />;

  const integrations = sysHealth?.integrations || {};

  return (
    <div className="page-section">
      <div className="page-actions">
        <h2>System & Provider Health</h2>
        <button className="secondary-button" onClick={loadHealth}>Refresh Checks</button>
      </div>

      <div className="stats-grid">
        <div className="form-card">
          <h3>Database</h3>
          <p>Status: <strong>{sysHealth?.database}</strong></p>
          <p>Students: {sysHealth?.counts?.students ?? 0} | Drives: {sysHealth?.counts?.placements ?? 0}</p>
          <p>Calls: {sysHealth?.counts?.calls ?? 0} | Campaigns: {sysHealth?.counts?.campaigns ?? 0}</p>
        </div>

        <div className="form-card">
          <h3>Google Gemini AI</h3>
          <p>Status: <strong>{integrations.gemini}</strong></p>
          <p>Fallback mode activates automatically if key is missing or rate-limited.</p>
        </div>

        <div className="form-card">
          <h3>Sarvam AI Speech</h3>
          <p>Status: <strong>{integrations.sarvam}</strong></p>
          <p>STT: {voiceHealth?.stt_model} | TTS: {voiceHealth?.tts_model}</p>
          <p>Audio Cache Ready: {voiceHealth?.audio_cache_ready ? "Yes" : "No"}</p>
        </div>

        <div className="form-card">
          <h3>Twilio Telephony</h3>
          <p>Status: <strong>{integrations.twilio}</strong></p>
          <p>Webhook Validation: {twilioHealth?.webhook_validation_enabled ? "Enabled" : "Disabled (Local Dev)"}</p>
          <p>Public URL Reachable: {twilioHealth?.public_url_reachable_by_twilio ? "Yes" : "No (Use ngrok/HTTPS)"}</p>
        </div>
      </div>

      <div className="form-card">
        <h3>Outbound Worker Pool ({workerHealth?.mode})</h3>
        <p>
          Active Tasks: <strong>{workerHealth?.active_worker_tasks ?? 0}</strong> |{" "}
          Running Campaigns: <strong>{workerHealth?.running_campaigns ?? 0}</strong> |{" "}
          In-Flight Calls: <strong>{workerHealth?.active_calls_in_flight ?? 0}</strong> |{" "}
          Queued: <strong>{workerHealth?.queued_recipients ?? 0}</strong>
        </p>
        <p style={{ marginTop: 6 }}>
          Max Concurrency: {workerHealth?.config?.max_concurrency} | Rate Limit: {workerHealth?.config?.rate_limit_per_minute}/min | Max Retries: {workerHealth?.config?.max_retries}
        </p>
      </div>

      <div className="form-card">
        <h3>Recent Call Errors</h3>
        {(sysHealth?.recent_errors || []).length === 0 ? (
          <p>No recent call errors recorded.</p>
        ) : (
          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Call ID</th>
                  <th>Status</th>
                  <th>Error Details</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {sysHealth.recent_errors.map((errItem) => (
                  <tr key={errItem.call_id}>
                    <td>{errItem.call_id}</td>
                    <td>{errItem.status}</td>
                    <td>{errItem.error_details}</td>
                    <td>{errItem.started_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
