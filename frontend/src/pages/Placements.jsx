import { useEffect, useState } from "react";
import { placementAPI } from "../services/api";
import { Loading, ErrorMessage, EmptyMessage } from "../components/Feedback";

export default function Placements() {
  const [placements, setPlacements] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [form, setForm] = useState({
    drive_code: "",
    company_name: "",
    job_role: "",
    eligibility_criteria: "Minimum CGPA 6.0",
    min_cgpa: 6,
    salary_package: "6 LPA",
    job_location: "Noida",
    application_deadline: "",
    eligible_branches: ["CSE"],
    required_skills: [],
  });

  async function loadPlacements() {
    try {
      setLoading(true);
      const response = await placementAPI.getAll({ limit: 100 });
      setPlacements(response.data.items || []);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Unable to load placements.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    placementAPI
      .getAll({ limit: 100 })
      .then((response) => {
        if (!active) return;
        setPlacements(response.data.items || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.response?.data?.detail || "Unable to load placements.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function addPlacement(e) {
    e.preventDefault();

    try {
      await placementAPI.create({
        ...form,
        min_cgpa: Number(form.min_cgpa),
      });

      setShowForm(false);
      await loadPlacements();
      alert("Placement drive created successfully.");
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to create placement.");
    }
  }

  async function deletePlacement(code) {
    if (!window.confirm("Delete this placement drive?")) return;

    try {
      await placementAPI.delete(code);
      await loadPlacements();
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to delete placement.");
    }
  }

  async function viewEligible(code) {
    try {
      const response = await placementAPI.getEligibleStudents(code);
      alert(`Eligible students: ${response.data.length ?? "See API response"}`);
      console.log("Eligible students:", response.data);
    } catch (err) {
      alert(err.response?.data?.detail || "Unable to fetch eligible students.");
    }
  }

  return (
    <div className="page-section">
      <div className="page-actions">
        <h2>Placement Drives</h2>
        <button className="primary-button" onClick={() => setShowForm(!showForm)}>
          {showForm ? "Close Form" : "+ Add Drive"}
        </button>
      </div>

      {showForm && (
        <form className="form-card" onSubmit={addPlacement}>
          <h3>Create Placement Drive</h3>

          {[
            ["drive_code", "Drive Code"],
            ["company_name", "Company Name"],
            ["job_role", "Job Role"],
            ["eligibility_criteria", "Eligibility Criteria"],
            ["min_cgpa", "Minimum CGPA"],
            ["salary_package", "Salary Package"],
            ["job_location", "Job Location"],
            ["application_deadline", "Application Deadline"],
          ].map(([key, label]) => (
            <label key={key}>
              {label}
              <input
                className="form-control"
                required
                type={key === "min_cgpa" ? "number" : key === "application_deadline" ? "date" : "text"}
                step={key === "min_cgpa" ? "0.01" : undefined}
                value={form[key]}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              />
            </label>
          ))}

          <button className="primary-button" type="submit">Create Drive</button>
        </form>
      )}

      {loading ? <Loading /> : error ? <ErrorMessage message={error} /> : (
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Drive Code</th>
                <th>Company</th>
                <th>Role</th>
                <th>Package</th>
                <th>Deadline</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {placements.map((p) => (
                <tr key={p.id}>
                  <td>{p.drive_code}</td>
                  <td>{p.company_name}</td>
                  <td>{p.job_role}</td>
                  <td>{p.salary_package}</td>
                  <td>{p.application_deadline}</td>
                  <td>{p.status}</td>
                  <td>
                    <button className="secondary-button" onClick={() => viewEligible(p.drive_code)}>
                      Eligible
                    </button>
                    <button className="danger-button" onClick={() => deletePlacement(p.drive_code)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {placements.length === 0 && <EmptyMessage />}
        </div>
      )}
    </div>
  );
}