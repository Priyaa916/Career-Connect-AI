import { useEffect, useState } from "react";
import { studentAPI, twilioAPI } from "../services/api";
import { Loading, ErrorMessage, EmptyMessage } from "../components/Feedback";

const initialForm = {
  student_id: "",
  full_name: "",
  phone_number: "",
  email: "",
  branch: "CSE",
  graduation_year: 2027,
  cgpa: 8,
  preferred_job_role: "Software Developer",
  preferred_language: "English",
};

export default function Students() {
  const [students, setStudents] = useState([]);
  const [search, setSearch] = useState("");
  const [form, setForm] = useState(initialForm);
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadStudents() {
    try {
      setLoading(true);
      const response = await studentAPI.getAll({ q: search, limit: 100 });
      setStudents(response.data.items || []);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to load students.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    studentAPI
      .getAll({ q: search, limit: 100 })
      .then((response) => {
        if (!active) return;
        setStudents(response.data.items || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to load students.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [search]);

  async function addStudent(e) {
    e.preventDefault();

    try {
      await studentAPI.create({
        ...form,
        graduation_year: Number(form.graduation_year),
        cgpa: Number(form.cgpa),
      });

      setForm(initialForm);
      setShowForm(false);
      await loadStudents();
      alert("Student added successfully.");
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to add student.");
    }
  }

  async function deleteStudent(id) {
    if (!window.confirm("Are you sure you want to delete this student?")) return;

    try {
      await studentAPI.delete(id);
      await loadStudents();
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to delete student.");
    }
  }

  async function importCSV(e) {
    const file = e.target.files[0];
    if (!file) return;

    try {
      const response = await studentAPI.importCSV(file);
      alert(`Import completed. Created: ${response.data.created}, Updated: ${response.data.updated}, Skipped: ${response.data.skipped}`);
      await loadStudents();
    } catch (err) {
      alert(err.response?.data?.detail || "CSV import failed.");
    }

    e.target.value = "";
  }

  async function callStudent(student) {
    if (!student.call_consent) {
      alert(`${student.full_name} has opted out of automated calls (call_consent=false).`);
      return;
    }
    if (!window.confirm(`Initiate an outbound placement call to ${student.full_name} (${student.phone_number})?`)) {
      return;
    }
    try {
      const res = await twilioAPI.triggerOutboundCall({
        student_id: student.student_id,
        purpose: "placement_notification",
      });
      if (res.data.ok) {
        alert(`Call initiated! Call ID: ${res.data.call_id}, Twilio SID: ${res.data.twilio_call_sid}`);
      } else {
        alert(`Call failed (${res.data.error_code}): ${res.data.error_message}`);
      }
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to initiate outbound call.");
    }
  }

  async function viewEligibleDrives(studentId) {
    try {
      const res = await studentAPI.getEligiblePlacements(studentId, true);
      const drives = (res.data || []).map((item) => `${item.placement.company_name} (${item.placement.drive_code})`);
      alert(drives.length ? `Eligible drives (${drives.length}):\n${drives.join("\n")}` : "No eligible open drives found.");
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to check eligible drives.");
    }
  }

  return (
    <div className="page-section">
      <div className="page-actions">
        <input
          className="form-control"
          placeholder="Search students..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />

        <label className="secondary-button">
          Import CSV
          <input type="file" accept=".csv" hidden onChange={importCSV} />
        </label>

        <button className="primary-button" onClick={() => setShowForm(!showForm)}>
          {showForm ? "Close Form" : "+ Add Student"}
        </button>
      </div>

      {showForm && (
        <form className="form-card" onSubmit={addStudent}>
          <h3>Add Student</h3>

          {Object.keys(initialForm).map((key) => (
            <label key={key}>
              {key.replaceAll("_", " ").toUpperCase()}

              <input
                required
                className="form-control"
                type={key === "graduation_year" || key === "cgpa" ? "number" : "text"}
                step={key === "cgpa" ? "0.01" : "1"}
                value={form[key]}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              />
            </label>
          ))}

          <button className="primary-button" type="submit">Save Student</button>
        </form>
      )}

      {loading ? <Loading /> : error ? <ErrorMessage message={error} /> : (
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Student ID</th>
                <th>Name</th>
                <th>Branch</th>
                <th>CGPA</th>
                <th>Graduation</th>
                <th>Language</th>
                <th>Consent</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {students.map((student) => (
                <tr key={student.id}>
                  <td>{student.student_id}</td>
                  <td>{student.full_name}</td>
                  <td>{student.branch}</td>
                  <td>{student.cgpa}</td>
                  <td>{student.graduation_year}</td>
                  <td>{student.preferred_language}</td>
                  <td>{student.call_consent ? "Yes" : "No"}</td>
                  <td className="action-buttons">
                    <button
                      className="secondary-button"
                      onClick={() => viewEligibleDrives(student.student_id)}
                    >
                      Drives
                    </button>
                    <button
                      className="primary-button"
                      disabled={!student.call_consent}
                      title={student.call_consent ? "Initiate outbound call" : "No call consent"}
                      onClick={() => callStudent(student)}
                    >
                      Call
                    </button>
                    <button className="danger-button" onClick={() => deleteStudent(student.student_id)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {students.length === 0 && <EmptyMessage message="No students found." />}
        </div>
      )}
    </div>
  );
}