import axios from "axios";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ||
  "https://careerconnect-ai-backend.onrender.com/api/v1"
).replace(/\/+$/, "");
export const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1$/, "");

const ADMIN_API_KEY = (import.meta.env.VITE_ADMIN_API_KEY || "").trim();

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
    ...(ADMIN_API_KEY ? { "X-Admin-API-Key": ADMIN_API_KEY } : {}),
  },
  timeout: 15000,
});

// Student APIs
export const studentAPI = {
  getAll: (params = {}) => api.get("/students", { params }),
  getById: (id) => api.get(`/students/${id}`),
  create: (data) => api.post("/students", data),
  update: (id, data) => api.patch(`/students/${id}`, data),
  delete: (id) => api.delete(`/students/${id}`),
  getEligiblePlacements: (id, onlyEligible = true) =>
    api.get(`/students/${id}/eligible-placements`, {
      params: { only_eligible: onlyEligible },
    }),
  importCSV: (file) => {
    const formData = new FormData();
    formData.append("file", file);
    return api.post("/students/import-csv", formData);
  },
};

// Placement APIs
export const placementAPI = {
  getAll: (params = {}) => api.get("/placements", { params }),
  getById: (id) => api.get(`/placements/${id}`),
  create: (data) => api.post("/placements", data),
  update: (id, data) => api.patch(`/placements/${id}`, data),
  delete: (id) => api.delete(`/placements/${id}`),
  getEligibleStudents: (id, consentOnly = false) =>
    api.get(`/placements/${id}/eligible-students`, {
      params: { consent_only: consentOnly },
    }),
};

// Campaign APIs
export const campaignAPI = {
  getAll: (params = {}) => api.get("/campaigns", { params }),
  getById: (id, params = {}) => api.get(`/campaigns/${id}`, { params }),
  getStats: (id) => api.get(`/campaigns/${id}/stats`),
  getRetries: (id) => api.get(`/campaigns/${id}/retries`),
  getWorkerHealth: () => api.get("/campaigns/worker-health"),
  preview: (data) => api.post("/campaigns/preview-eligible", data),
  create: (data) => api.post("/campaigns", data),
  schedule: (id, scheduledAt) =>
    api.post(`/campaigns/${id}/schedule`, { scheduled_at: scheduledAt }),
  addStudents: (id, studentIds) =>
    api.post(`/campaigns/${id}/students`, { student_ids: studentIds }),
  uploadCSV: (file, details) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("name", details.name);
    formData.append("purpose", details.purpose);
    if (details.drive_code) {
      formData.append("drive_code", details.drive_code);
    }
    return api.post("/campaigns/upload-csv", formData);
  },
  start: (id) => api.post(`/campaigns/${id}/start`),
  pause: (id) => api.post(`/campaigns/${id}/pause`),
  resume: (id) => api.post(`/campaigns/${id}/resume`),
  cancel: (id) => api.post(`/campaigns/${id}/cancel`),
};

// Call history APIs
export const callAPI = {
  getAll: (params = {}) => api.get("/calls", { params }),
  getSummary: () => api.get("/calls/summary"),
  getById: (id) => api.get(`/calls/${id}`),
  getTranscript: (id) => api.get(`/calls/${id}/transcript`),
  getRetries: (id) => api.get(`/calls/${id}/retries`),
};

// Twilio outbound individual call API
export const twilioAPI = {
  getHealth: () => api.get("/twilio/health"),
  triggerOutboundCall: (data) => api.post("/twilio/outbound/call", data),
};

// Mock Interviews & System Health APIs
export const mockInterviewAPI = {
  getAll: (params = {}) => api.get("/mock-interviews", { params }),
  getById: (id) => api.get(`/mock-interviews/${id}`),
  start: (data) => api.post("/mock-interviews/start", data),
  submitAnswer: (id, answer) => api.post(`/mock-interviews/${id}/answer`, { answer }),
  end: (id) => api.post(`/mock-interviews/${id}/end`),
};

export const healthAPI = {
  getSystemHealth: () => api.get("/health"),
  getVoiceHealth: () => api.get("/voice/health"),
  getTwilioHealth: () => api.get("/twilio/health"),
};

export default api;
