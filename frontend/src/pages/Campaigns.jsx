import { useEffect, useState } from "react";

import { campaignAPI, studentAPI } from "../services/api";

import {
  Loading,
  ErrorMessage,
  EmptyMessage,
} from "../components/Feedback";

export default function Campaigns() {
  const [campaigns, setCampaigns] = useState([]);
  const [students, setStudents] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [showForm, setShowForm] = useState(false);
  const [selectedStudents, setSelectedStudents] = useState([]);
  const [preview, setPreview] = useState(null);
  const [campaignDetail, setCampaignDetail] = useState(null);

  const [form, setForm] = useState({
    name: "",
    drive_code: "",
    purpose: "placement_notification",
    max_concurrency: 5,
    rate_limit_per_minute: 30,
    max_retries: 3,
    scheduled_at: "",
  });

  async function loadCampaigns() {
    try {
      setLoading(true);

      const response = await campaignAPI.getAll();

      setCampaigns(response.data || []);
      setError("");
    } catch (err) {
      setError(
        err.response?.data?.detail || "Unable to load campaigns."
      );
    } finally {
      setLoading(false);
    }
  }

  async function loadStudents() {
    try {
      const response = await studentAPI.getAll({ limit: 200 });

      setStudents(response.data.items || []);
    } catch (err) {
      console.error("Unable to load students:", err);
    }
  }

  useEffect(() => {
    let active = true;
    campaignAPI
      .getAll()
      .then((response) => {
        if (!active) return;
        setCampaigns(response.data || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to load campaigns.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    studentAPI
      .getAll({ limit: 200 })
      .then((response) => {
        if (active) setStudents(response.data.items || []);
      })
      .catch((err) => {
        console.error("Unable to load students:", err);
      });
    return () => {
      active = false;
    };
  }, []);

  function toggleStudent(id) {
    setSelectedStudents((previous) =>
      previous.includes(id)
        ? previous.filter((studentId) => studentId !== id)
        : [...previous, id]
    );

    setPreview(null);
  }

  async function previewStudents() {
    if (!form.drive_code.trim() && selectedStudents.length === 0) {
      alert("Enter a drive code or select at least one student.");
      return;
    }

    try {
      const response = await campaignAPI.preview({
        drive_code: form.drive_code.trim() || null,
        student_ids: selectedStudents.length
          ? selectedStudents
          : null,
        include_ineligible: false,
      });

      setPreview(response.data);

      setSelectedStudents(
        response.data.selected.map((student) => student.student_id)
      );
    } catch (err) {
      alert(
        err.response?.data?.detail || "Unable to preview students."
      );
    }
  }

  async function createCampaign(e) {
    e.preventDefault();

    try {
      await campaignAPI.create({
        ...form,

        drive_code: form.drive_code.trim() || null,

        student_ids: selectedStudents.length
          ? selectedStudents
          : null,

        max_concurrency: Number(form.max_concurrency),
        rate_limit_per_minute: Number(form.rate_limit_per_minute),
        max_retries: Number(form.max_retries),
        scheduled_at: form.scheduled_at ? new Date(form.scheduled_at).toISOString() : null,
      });

      alert("Campaign created successfully.");

      setShowForm(false);
      setPreview(null);
      setSelectedStudents([]);

      setForm({
        name: "",
        drive_code: "",
        purpose: "placement_notification",
        max_concurrency: 5,
        rate_limit_per_minute: 30,
        max_retries: 3,
        scheduled_at: "",
      });

      await loadCampaigns();
    } catch (err) {
      alert(
        err.response?.data?.detail || "Unable to create campaign."
      );
    }
  }

  async function uploadCSV(e) {
    const file = e.target.files[0];

    if (!file) return;

    const name = window.prompt("Enter a name for this campaign:");

    if (!name || name.trim().length < 3) {
      alert("Please enter a campaign name of at least 3 characters.");
      e.target.value = "";
      return;
    }

    try {
      await campaignAPI.uploadCSV(file, {
        name: name.trim(),
        purpose: form.purpose,
        drive_code: form.drive_code.trim(),
      });

      alert("CSV uploaded and campaign created successfully.");

      await loadCampaigns();
      await loadStudents();
    } catch (err) {
      alert(
        err.response?.data?.detail || "CSV upload failed."
      );
    }

    e.target.value = "";
  }

  async function addRecipients(campaignId) {
    const ids = window.prompt(
      "Enter student IDs separated by commas:"
    );

    if (!ids) return;

    const studentIds = ids
      .split(",")
      .map((id) => id.trim())
      .filter(Boolean);

    if (!studentIds.length) return;

    try {
      await campaignAPI.addStudents(campaignId, studentIds);

      alert("Students added to campaign successfully.");

      await loadCampaigns();
    } catch (err) {
      alert(
        err.response?.data?.detail || "Unable to add students."
      );
    }
  }

  async function performAction(action, id) {
    const messages = {
      start:
        "Starting this campaign may place real phone calls. Continue?",
      resume:
        "Resuming this campaign may initiate real phone calls. Continue?",
      pause: "Pause this campaign?",
      cancel: "Cancel this campaign?",
    };

    if (!window.confirm(messages[action])) return;

    try {
      await campaignAPI[action](id);

      alert(`Campaign ${action} request completed.`);

      await loadCampaigns();
    } catch (err) {
      alert(
        err.response?.data?.detail ||
          `Unable to ${action} campaign.`
      );
    }
  }

  async function inspectCampaign(id) {
    try {
      const [detailRes, statsRes, retriesRes] = await Promise.all([
        campaignAPI.getById(id),
        campaignAPI.getStats(id),
        campaignAPI.getRetries(id),
      ]);
      setCampaignDetail({
        detail: detailRes.data,
        stats: statsRes.data,
        retries: retriesRes.data,
      });
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to load campaign details.");
    }
  }

  return (
    <div className="page-section">

      {/* Header */}
      <div className="page-actions">
        <h2>Outbound Campaigns</h2>

        <button
          className="primary-button"
          onClick={() => setShowForm(!showForm)}
        >
          {showForm ? "Close Form" : "+ Create Campaign"}
        </button>
      </div>

      {/* Campaign Creation Form */}
      {showForm && (
        <form className="form-card" onSubmit={createCampaign}>

          <h3>Create Campaign</h3>

          <label>
            Campaign Name

            <input
              className="form-control"
              required
              minLength={3}
              value={form.name}
              onChange={(e) =>
                setForm({ ...form, name: e.target.value })
              }
            />
          </label>

          <label>
            Drive Code (optional)

            <input
              className="form-control"
              value={form.drive_code}
              onChange={(e) => {
                setForm({
                  ...form,
                  drive_code: e.target.value,
                });

                setPreview(null);
              }}
            />
          </label>

          <label>
            Purpose

            <select
              className="form-control"
              value={form.purpose}
              onChange={(e) =>
                setForm({ ...form, purpose: e.target.value })
              }
            >
              <option value="placement_notification">
                Placement Notification
              </option>

              <option value="assessment_reminder">
                Assessment Reminder
              </option>

              <option value="interview_reminder">
                Interview Reminder
              </option>

              <option value="general_checkin">
                General Check-in
              </option>
            </select>
          </label>

          <label>
            Maximum Concurrency

            <input
              className="form-control"
              type="number"
              min="1"
              max="50"
              value={form.max_concurrency}
              onChange={(e) =>
                setForm({
                  ...form,
                  max_concurrency: e.target.value,
                })
              }
            />
          </label>

          <label>
            Rate Limit Per Minute

            <input
              className="form-control"
              type="number"
              min="1"
              max="600"
              value={form.rate_limit_per_minute}
              onChange={(e) =>
                setForm({
                  ...form,
                  rate_limit_per_minute: e.target.value,
                })
              }
            />
          </label>

          <label>
            Maximum Retries

            <input
              className="form-control"
              type="number"
              min="0"
              max="10"
              value={form.max_retries}
              onChange={(e) =>
                setForm({
                  ...form,
                  max_retries: e.target.value,
                })
              }
            />
          </label>

          <label>
            Schedule Start Time (optional)

            <input
              className="form-control"
              type="datetime-local"
              value={form.scheduled_at}
              onChange={(e) =>
                setForm({
                  ...form,
                  scheduled_at: e.target.value,
                })
              }
            />
          </label>

          <hr />

          {/* Student Selection */}
          <h3>Select Students</h3>

          <p>
            Select students manually or enter a placement drive code.
          </p>

          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Select</th>
                  <th>Student ID</th>
                  <th>Name</th>
                  <th>Branch</th>
                  <th>CGPA</th>
                  <th>Consent</th>
                </tr>
              </thead>

              <tbody>
                {students.map((student) => (
                  <tr key={student.id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedStudents.includes(
                          student.student_id
                        )}
                        onChange={() =>
                          toggleStudent(student.student_id)
                        }
                      />
                    </td>

                    <td>{student.student_id}</td>
                    <td>{student.full_name}</td>
                    <td>{student.branch}</td>
                    <td>{student.cgpa}</td>

                    <td>
                      {student.call_consent ? "Yes" : "No"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p>
            Selected students: <strong>{selectedStudents.length}</strong>
          </p>

          <button
            type="button"
            className="secondary-button"
            onClick={previewStudents}
          >
            Preview Eligible Students
          </button>

          {/* Preview Results */}
          {preview && (
            <div className="form-card">

              <h3>Eligibility Preview</h3>

              <p>
                Total evaluated: {preview.total_evaluated}
              </p>

              <p>
                Eligible students: {preview.selected_count}
              </p>

              <p>
                Excluded students: {preview.excluded_count}
              </p>

              <h4>Eligible Students</h4>

              {preview.selected.map((student) => (
                <p key={student.student_id}>
                  {student.full_name} ({student.student_id})
                  — {student.branch}
                </p>
              ))}

              {preview.excluded.length > 0 && (
                <>
                  <h4>Excluded Students</h4>

                  {preview.excluded.map((student) => (
                    <p key={student.student_id}>
                      {student.full_name} ({student.student_id})
                      — {student.reasons.join(", ")}
                    </p>
                  ))}
                </>
              )}
            </div>
          )}

          <button
            className="primary-button"
            type="submit"
          >
            Create Campaign
          </button>

        </form>
      )}

      {/* CSV Upload */}
      <div className="form-card">
        <h3>Import Students Through CSV</h3>

        <p>
          Upload a CSV containing student details. A campaign
          will be created using the uploaded students.
        </p>

        <p>
          Required column: <strong>student_id</strong>.
          Existing students can be referenced by their student ID.
        </p>

        <label className="secondary-button">
          Upload CSV

          <input
            type="file"
            accept=".csv"
            hidden
            onChange={uploadCSV}
          />
        </label>
      </div>

      {/* Campaign Detail & Retry Inspector */}
      {campaignDetail && (
        <div className="form-card">
          <div className="page-actions">
            <h3>{campaignDetail.detail.name} — Stats & Recipients</h3>
            <button className="danger-button" onClick={() => setCampaignDetail(null)}>Close</button>
          </div>
          <p>
            <strong>Status:</strong> {campaignDetail.stats.status} |{" "}
            <strong>Progress:</strong> {campaignDetail.stats.progress_percent}% |{" "}
            <strong>Total Retries:</strong> {campaignDetail.stats.total_retries}
            {campaignDetail.detail.scheduled_at && (
              <> | <strong>Scheduled:</strong> {campaignDetail.detail.scheduled_at}</>
            )}
          </p>
          <div className="table-container" style={{ marginTop: 12 }}>
            <table>
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Phone</th>
                  <th>Status</th>
                  <th>Retries</th>
                  <th>Last Call ID</th>
                  <th>Last Error</th>
                </tr>
              </thead>
              <tbody>
                {(campaignDetail.detail.recipients || []).map((r) => (
                  <tr key={r.id}>
                    <td>{r.student_id}</td>
                    <td>{r.phone_number}</td>
                    <td>{r.status}</td>
                    <td>{r.retry_count}</td>
                    <td>{r.last_call_id || "-"}</td>
                    <td>{r.last_error || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Campaign List */}
      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorMessage message={error} />
      ) : (
        <div className="table-container">

          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Purpose</th>
                <th>Status</th>
                <th>Total</th>
                <th>Pending</th>
                <th>Completed</th>
                <th>Failed</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {campaigns.map((c) => (
                <tr key={c.campaign_id}>

                  <td>{c.name}</td>
                  <td>{c.purpose}</td>
                  <td>{c.status}</td>
                  <td>{c.total_recipients}</td>
                  <td>{c.pending_count}</td>
                  <td>{c.completed_count}</td>
                  <td>{c.failed_count}</td>

                  <td className="action-buttons">

                    <button
                      className="secondary-button"
                      onClick={() => inspectCampaign(c.campaign_id)}
                    >
                      Inspect
                    </button>

                    <button
                      className="secondary-button"
                      onClick={() => addRecipients(c.campaign_id)}
                    >
                      Add Students
                    </button>

                    {["start", "pause", "resume", "cancel"].map(
                      (action) => (
                        <button
                          key={action}
                          className="secondary-button"
                          onClick={() =>
                            performAction(action, c.campaign_id)
                          }
                        >
                          {action}
                        </button>
                      )
                    )}

                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {campaigns.length === 0 && (
            <EmptyMessage message="No campaigns created yet." />
          )}

        </div>
      )}

    </div>
  );
}
