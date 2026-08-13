import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  Bot,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Download,
  ExternalLink,
  FileSpreadsheet,
  Filter,
  Gauge,
  History,
  LayoutDashboard,
  LoaderCircle,
  MapPin,
  Play,
  Plus,
  Save,
  Search,
  Settings2,
  ShieldCheck,
  Upload,
  UserRound,
  X,
} from "lucide-react";
import "./styles.css";
import "./ai.css";

const defaultSettings = {
  searches: [{ keywords: "", location: "", date_posted: "past_week", workplace_type: "any", experience_level: "any" }],
  preferences: {
    include_keywords: [], exclude_keywords: [], preferred_locations: [], minimum_match_score: 50,
    max_applications_per_run: 10, easy_apply_only: true,
  },
  applicant: {
    resume_path: "resume/resume.pdf", name: "", email: "", headline: "", phone: "", city: "", years_of_experience: "",
    current_company: "", notice_period: "", salary_expectation: "", current_ctc: "", expected_ctc: "",
    accepts_contract_roles: "", accepts_b2b_contract: "", accepts_us_timezone_overlap: "",
    accepts_background_check: "", accepts_remote_work: "",
  },
  answers: {},
  ai: { enabled: true, model: "gpt-5.4-nano", minimum_confidence: 0.85, max_calls_per_run: 25, timeout_seconds: 20 },
};

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || payload.message || `Request failed (${response.status})`);
  }
  return response.headers.get("content-type")?.includes("application/json") ? response.json() : response;
}

function splitList(value) {
  return value.split(/[,\n]/).map((item) => item.trim()).filter(Boolean);
}

function StatusPill({ status }) {
  const label = (status || "unknown").replaceAll("_", " ");
  return <span className={`status status-${status || "unknown"}`}>{label}</span>;
}

function StatCard({ icon: Icon, label, value, note, tone }) {
  return (
    <article className="stat-card">
      <div className={`stat-icon ${tone}`}><Icon size={20} /></div>
      <div><span>{label}</span><strong>{value}</strong><small>{note}</small></div>
    </article>
  );
}

function Dashboard({ summary, runs, onNavigate }) {
  const recent = runs.slice(0, 5);
  return (
    <div className="page-stack">
      <section className="hero-panel">
        <div>
          <div className="eyebrow"><Activity size={14} /> Local automation workspace</div>
          <h1>Your job search,<br /><em>under control.</em></h1>
          <p>Configure once, run safely, and keep every application accountable—from match score to final outcome.</p>
        </div>
        <button className="primary-button hero-cta" onClick={() => onNavigate("automation")}><Play size={17} fill="currentColor" /> Start a run</button>
      </section>

      <section className="stats-grid">
        <StatCard icon={History} label="Total runs" value={summary.total_runs || 0} note={`${summary.completed_runs || 0} completed`} tone="blue" />
        <StatCard icon={BriefcaseBusiness} label="Jobs reviewed" value={summary.total_jobs || 0} note={`${summary.avg_match_score || 0}% avg. match`} tone="violet" />
        <StatCard icon={CheckCircle2} label="Applications sent" value={summary.submitted || 0} note={`${summary.ready_for_review || 0} ready to review`} tone="green" />
        <StatCard icon={Gauge} label="Submission rate" value={`${summary.submission_rate || 0}%`} note="of processed jobs" tone="amber" />
      </section>

      <section className="two-column">
        <div className="panel">
          <div className="panel-heading"><div><span className="section-kicker">Recent activity</span><h2>Automation runs</h2></div><button className="text-button" onClick={() => onNavigate("runs")}>View all <ChevronRight size={15} /></button></div>
          <div className="run-list">
            {recent.length ? recent.map((run) => (
              <div className="run-row" key={run.id}>
                <div className="run-mark"><Bot size={18} /></div>
                <div className="run-copy"><strong>Run #{run.id}</strong><span>{run.profile_name || "Default profile"} · {run.started_at}</span></div>
                <div className="run-count"><strong>{run.submitted_count || 0}</strong><span>submitted</span></div>
                <StatusPill status={run.status} />
              </div>
            )) : <EmptyState text="No automation runs yet." />}
          </div>
        </div>
        <div className="panel health-panel">
          <div className="panel-heading"><div><span className="section-kicker">Readiness</span><h2>System check</h2></div><ShieldCheck className="health-shield" size={28} /></div>
          <div className="health-list">
            <div><CheckCircle2 /><span><strong>Local data store</strong><small>Application history is ready</small></span></div>
            <div className={summary.resume_ready ? "" : "warning"}>{summary.resume_ready ? <CheckCircle2 /> : <Upload />}<span><strong>Resume</strong><small>{summary.resume_ready ? "PDF ready for applications" : "Upload a resume in Profile"}</small></span></div>
            <div><CheckCircle2 /><span><strong>Safety review</strong><small>Final submission control enabled</small></span></div>
          </div>
        </div>
      </section>
    </div>
  );
}

function EmptyState({ text }) {
  return <div className="empty-state"><Search size={22} /><span>{text}</span></div>;
}

function Automation({ settings, saveSettings, activeRun, startRun, aiStatus }) {
  const [autoSubmit, setAutoSubmit] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const updateSearch = (index, key, value) => {
    const searches = settings.searches.map((search, i) => i === index ? { ...search, [key]: value } : search);
    saveSettings({ ...settings, searches }, false);
  };
  const addSearch = () => saveSettings({ ...settings, searches: [...settings.searches, { ...defaultSettings.searches[0] }] }, false);
  const removeSearch = (index) => saveSettings({ ...settings, searches: settings.searches.filter((_, i) => i !== index) }, false);
  const handleSave = async () => { setSaving(true); setError(""); try { await saveSettings(settings, true); } catch (e) { setError(e.message); } finally { setSaving(false); } };
  const handleStart = async () => { setError(""); try { await saveSettings(settings, true); await startRun(autoSubmit); } catch (e) { setError(e.message); } };
  return (
    <div className="page-stack compact">
      <PageHeader kicker="Automation" title="Build your search run" description="Add multiple roles and locations. ApplyPilot scores every result against one flexible profile." />
      {activeRun && ["queued", "running", "login_required"].includes(activeRun.status) && (
        <div className="active-banner"><LoaderCircle className="spin" /><div><strong>Run #{activeRun.id} is {activeRun.status.replace("_", " ")}</strong><span>{activeRun.message}</span></div></div>
      )}
      <section className={`ai-status-card ${aiStatus.available ? "ready" : "warning"}`}>
        <div className="ai-status-icon"><Bot size={20} /></div>
        <div><span className="section-kicker">OpenAI field intelligence</span><h2>{aiStatus.message || "Checking AI configuration…"}</h2><p>{aiStatus.available ? `${aiStatus.model} will map unknown fields only when answers are grounded in your profile.` : "Create .env from .env.example and add OPENAI_API_KEY, then restart npm run dev."}</p></div>
        <label className="toggle-line"><input type="checkbox" checked={settings.ai?.enabled ?? true} onChange={(e) => saveSettings({ ...settings, ai: { ...defaultSettings.ai, ...settings.ai, enabled: e.target.checked } }, false)} /><span><b>Use AI mapper</b><small>Sensitive questions always require saved answers</small></span></label>
      </section>
      <section className="panel form-panel">
        <div className="panel-heading"><div><span className="section-kicker">01 · Search targets</span><h2>Roles to discover</h2></div><button className="secondary-button" onClick={addSearch}><Plus size={16} /> Add search</button></div>
        <div className="search-builder">
          {settings.searches.map((search, index) => (
            <div className="search-card" key={index}>
              <div className="search-number">{String(index + 1).padStart(2, "0")}</div>
              <label><span>Job title / keywords</span><input value={search.keywords} onChange={(e) => updateSearch(index, "keywords", e.target.value)} placeholder="e.g. Product Designer" /></label>
              <label><span>Location</span><input value={search.location} onChange={(e) => updateSearch(index, "location", e.target.value)} placeholder="e.g. Bengaluru or Remote" /></label>
              <label><span>Posted within</span><select value={search.date_posted || "past_week"} onChange={(e) => updateSearch(index, "date_posted", e.target.value)}><option value="any">Any time</option><option value="past_24_hours">Past 24 hours</option><option value="past_week">Past week</option><option value="past_month">Past month</option></select></label>
              <label><span>Workplace</span><select value={search.workplace_type || "any"} onChange={(e) => updateSearch(index, "workplace_type", e.target.value)}><option value="any">Any</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">On-site</option></select></label>
              <label><span>Experience</span><select value={search.experience_level || "any"} onChange={(e) => updateSearch(index, "experience_level", e.target.value)}><option value="any">Any level</option><option value="internship">Internship</option><option value="entry">Entry level</option><option value="associate">Associate</option><option value="mid_senior">Mid–Senior</option><option value="director">Director</option><option value="executive">Executive</option></select></label>
              {settings.searches.length > 1 && <button aria-label="Remove search" className="icon-button remove" onClick={() => removeSearch(index)}><X size={17} /></button>}
            </div>
          ))}
        </div>
      </section>

      <section className="panel form-panel">
        <div className="panel-heading"><div><span className="section-kicker">02 · Run controls</span><h2>Match and application limits</h2></div></div>
        <div className="control-grid">
          <label><span>Minimum match score</span><div className="range-wrap"><input type="range" min="0" max="100" step="5" value={settings.preferences.minimum_match_score} onChange={(e) => saveSettings({ ...settings, preferences: { ...settings.preferences, minimum_match_score: Number(e.target.value) } }, false)} /><b>{settings.preferences.minimum_match_score}%</b></div></label>
          <label><span>Maximum applications this run</span><input type="number" min="1" max="100" value={settings.preferences.max_applications_per_run} onChange={(e) => saveSettings({ ...settings, preferences: { ...settings.preferences, max_applications_per_run: Number(e.target.value) } }, false)} /></label>
          <label className="toggle-line"><input type="checkbox" checked={settings.preferences.easy_apply_only} onChange={(e) => saveSettings({ ...settings, preferences: { ...settings.preferences, easy_apply_only: e.target.checked } }, false)} /><span><b>Easy Apply only</b><small>Ignore applications that leave LinkedIn</small></span></label>
          <label className="toggle-line danger-toggle"><input type="checkbox" checked={autoSubmit} onChange={(e) => setAutoSubmit(e.target.checked)} /><span><b>Allow final submission</b><small>When off, forms stop at review</small></span></label>
        </div>
        {error && <div className="error-message">{error}</div>}
        <div className="form-actions"><button className="secondary-button" onClick={handleSave} disabled={saving}><Save size={16} /> {saving ? "Saving…" : "Save setup"}</button><button className="primary-button" onClick={handleStart} disabled={activeRun && ["queued", "running", "login_required"].includes(activeRun.status)}><Play size={17} fill="currentColor" /> Start automation</button></div>
      </section>
    </div>
  );
}

function Profile({ settings, saveSettings, resumeReady, resumeProfile, refresh }) {
  const [answersText, setAnswersText] = useState(Object.entries(settings.answers || {}).map(([k, v]) => `${k} = ${v}`).join("\n"));
  const [message, setMessage] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const applicant = settings.applicant;
  const pref = settings.preferences;
  const setApplicant = (key, value) => saveSettings({ ...settings, applicant: { ...applicant, [key]: value } }, false);
  const uploadResume = async (file) => {
    if (!file) return;
    setAnalyzing(true); setMessage("");
    try {
      const body = new FormData(); body.append("file", file);
      const result = await api("/api/resume", { method: "POST", body });
      setMessage(`Resume analyzed: ${result.profile?.skills?.length || 0} skills and ${result.profile?.recommended_roles?.length || 0} suitable roles found.`);
      await refresh();
    } catch (error) { setMessage(error.message); } finally { setAnalyzing(false); }
  };
  const analyzeResume = async () => {
    setAnalyzing(true); setMessage("");
    try { const result = await api("/api/resume/analyze", { method: "POST" }); setMessage(`Resume re-analyzed: ${result.profile.skills.length} skills found.`); await refresh(); }
    catch (error) { setMessage(error.message); } finally { setAnalyzing(false); }
  };
  const submit = async () => {
    const answers = {};
    answersText.split("\n").forEach((line) => { const idx = line.indexOf("="); if (idx > 0) answers[line.slice(0, idx).trim().toLowerCase()] = line.slice(idx + 1).trim(); });
    await saveSettings({ ...settings, answers }, true); setMessage("Profile saved.");
  };
  return (
    <div className="page-stack compact">
      <PageHeader kicker="Candidate profile" title="One profile, any field" description="Sales, engineering, design, operations, finance—matching is driven entirely by your skills and preferences." />
      <section className="panel form-panel">
        <div className="panel-heading"><div><span className="section-kicker">Personal details</span><h2>Application identity</h2></div><div className={`resume-state ${resumeReady ? "ready" : ""}`}><FileSpreadsheet size={17} /> {resumeReady ? "Resume ready" : "Resume missing"}</div></div>
        <div className="fields-grid">
          {[['name','Full name'],['email','Email'],['phone','Phone number'],['headline','Professional headline'],['city','Current city'],['years_of_experience','Years of experience'],['current_company','Current company'],['notice_period','Notice period'],['current_ctc','Current CTC'],['expected_ctc','Expected CTC'],['salary_expectation','Annual salary expectation']].map(([key,label]) => <label key={key}><span>{label}</span><input value={applicant[key] || ""} onChange={(e) => setApplicant(key, e.target.value)} placeholder={label} /></label>)}
          {[
            ['accepts_contract_roles','Accept contract roles?'],
            ['accepts_b2b_contract','Accept B2B contractor setup?'],
            ['accepts_us_timezone_overlap','Accept US-timezone overlap?'],
            ['accepts_background_check','Accept background check?'],
            ['accepts_remote_work','Comfortable with remote work?'],
          ].map(([key,label]) => <label key={key}><span>{label}</span><select value={applicant[key] || ""} onChange={(e) => setApplicant(key, e.target.value)}><option value="">Select Yes or No</option><option value="Yes">Yes</option><option value="No">No</option></select></label>)}
          <label className="upload-field"><span>Resume (PDF or DOCX)</span><div><Upload size={18} /><b>{analyzing ? "Analyzing resume…" : "Choose resume"}</b><small>Details, skills and suitable roles are extracted locally</small><input disabled={analyzing} type="file" accept=".pdf,.docx" onChange={(e) => uploadResume(e.target.files?.[0])} /></div></label>
        </div>
        {resumeProfile && <div className="resume-intelligence"><div className="panel-heading"><div><span className="section-kicker">Resume intelligence</span><h2>{resumeProfile.headline || "Extracted candidate profile"}</h2></div><span className="analysis-badge">Local analysis</span></div><div className="intelligence-grid"><div><b>Recommended searches</b><div className="chip-list">{(resumeProfile.recommended_roles || []).map((role) => <span key={role}>{role}</span>)}</div></div><div><b>Detected skills</b><div className="chip-list">{(resumeProfile.skills || []).slice(0, 18).map((skill) => <span key={skill}>{skill}</span>)}</div></div></div></div>}
        <div className="form-actions"><button className="secondary-button" disabled={!resumeReady || analyzing} onClick={analyzeResume}><Gauge size={16} /> {analyzing ? "Analyzing…" : "Analyze saved resume"}</button></div>
      </section>
      <section className="panel form-panel">
        <div className="panel-heading"><div><span className="section-kicker">Match intelligence</span><h2>What makes a job right?</h2></div></div>
        <div className="fields-grid two">
          <label><span>Preferred skills / keywords</span><textarea value={pref.include_keywords.join(", ")} onChange={(e) => saveSettings({ ...settings, preferences: { ...pref, include_keywords: splitList(e.target.value) } }, false)} placeholder="Python, React, Sales, SEO…" /></label>
          <label><span>Exclude jobs containing</span><textarea value={pref.exclude_keywords.join(", ")} onChange={(e) => saveSettings({ ...settings, preferences: { ...pref, exclude_keywords: splitList(e.target.value) } }, false)} placeholder="Unpaid, internship…" /></label>
          <label><span>Preferred locations</span><textarea value={pref.preferred_locations.join(", ")} onChange={(e) => saveSettings({ ...settings, preferences: { ...pref, preferred_locations: splitList(e.target.value) } }, false)} placeholder="Remote, India, Bengaluru…" /></label>
          <label><span>Screening answers</span><textarea value={answersText} onChange={(e) => setAnswersText(e.target.value)} placeholder={'question text = answer\nrequire sponsorship = No'} /></label>
        </div>
        {message && <div className="success-message">{message}</div>}
        <div className="form-actions"><button className="primary-button" onClick={submit}><Save size={16} /> Save candidate profile</button></div>
      </section>
    </div>
  );
}

function Applications({ applications, filters, setFilters, exportExcel }) {
  return (
    <div className="page-stack compact">
      <PageHeader kicker="Application history" title="Every opportunity, accounted for" description="Filter, audit and export the complete record of jobs discovered by every automation run." action={<div className="header-actions"><button className="secondary-button" onClick={() => exportExcel(false)}><Download size={17} /> Export filtered</button><button className="primary-button" onClick={() => exportExcel(true)}><FileSpreadsheet size={17} /> Export all details</button></div>} />
      <section className="panel table-panel">
        <div className="filter-bar">
          <div className="search-input"><Search size={17} /><input value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} placeholder="Search title or company" /></div>
          <label><Filter size={15} /><select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}><option value="">All statuses</option><option value="submitted">Submitted</option><option value="ready_for_review">Ready for review</option><option value="skipped">Skipped</option><option value="no_easy_apply">No Easy Apply</option><option value="needs_manual_answer">Needs answer</option></select></label>
          <label><Gauge size={15} /><select value={filters.min_score} onChange={(e) => setFilters({ ...filters, min_score: e.target.value })}><option value="0">Any score</option><option value="50">50%+</option><option value="70">70%+</option><option value="90">90%+</option></select></label>
        </div>
        <div className="table-scroll">
          <table><thead><tr><th>Job</th><th>Company / location</th><th>Match</th><th>Status</th><th>Run</th><th>Processed</th><th></th></tr></thead><tbody>
            {applications.length ? applications.map((job) => <tr key={job.job_id}>
              <td><strong>{job.title || "Unknown title"}</strong><small>ID {job.job_id}</small></td>
              <td><span>{job.company || "Unknown company"}</span><small><MapPin size={12} /> {job.location || "Not captured"}</small></td>
              <td><div className="score"><b>{job.score}%</b><span><i style={{ width: `${job.score}%` }} /></span></div></td>
              <td><StatusPill status={job.status} /></td><td>#{job.run_id || "—"}</td><td>{job.updated_at || job.created_at}</td>
              <td><a className="icon-button" href={job.url} target="_blank" rel="noreferrer" aria-label="Open LinkedIn job"><ExternalLink size={16} /></a></td>
            </tr>) : <tr><td colSpan="7"><EmptyState text="No applications match these filters." /></td></tr>}
          </tbody></table>
        </div>
      </section>
    </div>
  );
}

function Runs({ runs }) {
  return <div className="page-stack compact"><PageHeader kicker="Run ledger" title="A complete automation timeline" description="Every start is counted, including completed, failed and login-interrupted runs." /><section className="panel table-panel"><div className="table-scroll"><table><thead><tr><th>Run</th><th>Profile</th><th>Status</th><th>Reviewed</th><th>Matched</th><th>Submitted</th><th>Started</th><th>Message</th></tr></thead><tbody>{runs.map((run) => <tr key={run.id}><td><strong>#{run.id}</strong></td><td>{run.profile_name}</td><td><StatusPill status={run.status} /></td><td>{run.processed_count}</td><td>{run.matched_count}</td><td>{run.submitted_count}</td><td>{run.started_at}</td><td>{run.message}</td></tr>)}</tbody></table></div></section></div>;
}

function PageHeader({ kicker, title, description, action }) {
  return <header className="page-header"><div><span className="section-kicker">{kicker}</span><h1>{title}</h1><p>{description}</p></div>{action}</header>;
}

function App() {
  const [page, setPage] = useState("dashboard");
  const [settings, setSettings] = useState(defaultSettings);
  const [summary, setSummary] = useState({});
  const [runs, setRuns] = useState([]);
  const [applications, setApplications] = useState([]);
  const [activeRun, setActiveRun] = useState(null);
  const [resumeProfile, setResumeProfile] = useState(null);
  const [aiStatus, setAiStatus] = useState({ available: false, configured: false, model: "gpt-5.4-nano", message: "Checking AI configuration…" });
  const [filters, setFilters] = useState({ q: "", status: "", min_score: "0" });
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState("");

  const refresh = async () => {
    const [settingsData, summaryData, runsData, profileData, aiData] = await Promise.all([api("/api/settings"), api("/api/dashboard"), api("/api/runs"), api("/api/resume-profile"), api("/api/ai/status")]);
    setSettings(settingsData); setSummary(summaryData); setRuns(runsData);
    setResumeProfile(profileData.profile || null);
    setAiStatus(aiData);
    const active = runsData.find((run) => ["queued", "running", "login_required"].includes(run.status)); setActiveRun(active || null);
    setLoading(false);
  };
  useEffect(() => { refresh().catch((e) => { setToast(e.message); setLoading(false); }); }, []);
  useEffect(() => {
    const params = new URLSearchParams(); if (filters.q) params.set("q", filters.q); if (filters.status) params.set("status", filters.status); if (filters.min_score) params.set("min_score", filters.min_score);
    api(`/api/applications?${params}`).then(setApplications).catch((e) => setToast(e.message));
  }, [filters, runs]);
  useEffect(() => {
    if (!activeRun) return;
    const timer = setInterval(() => refresh().catch(() => {}), 2500); return () => clearInterval(timer);
  }, [activeRun?.id]);

  const saveSettings = async (next, persist) => {
    setSettings(next);
    if (persist) { const saved = await api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(next) }); setSettings(saved); setToast("Settings saved"); }
  };
  const startRun = async (auto_submit) => { const run = await api("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ auto_submit }) }); setActiveRun(run); setToast(`Run #${run.id} started`); };
  const exportExcel = (all = false) => { const selected = all ? { q: "", status: "", min_score: 0 } : filters; window.location.href = `/api/export.xlsx?status=${encodeURIComponent(selected.status)}&min_score=${encodeURIComponent(selected.min_score || 0)}&q=${encodeURIComponent(selected.q)}`; };
  const nav = [
    ["dashboard", LayoutDashboard, "Overview"], ["automation", Bot, "Automation"], ["applications", BriefcaseBusiness, "Applications"], ["runs", History, "Runs"], ["profile", UserRound, "Profile"],
  ];
  if (loading) return <div className="loading-screen"><div className="brand-mark"><Bot /></div><LoaderCircle className="spin" /><span>Preparing your workspace…</span></div>;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Bot size={21} /></div><div><strong>ApplyPilot</strong><span>Local workspace</span></div></div>
        <nav>{nav.map(([id, Icon, label]) => <button key={id} className={page === id ? "active" : ""} onClick={() => setPage(id)}><Icon size={18} /><span>{label}</span>{page === id && <i />}</button>)}</nav>
        <div className="sidebar-note"><ShieldCheck size={19} /><div><strong>Private by design</strong><span>Your resume and history stay on this Mac.</span></div></div>
      </aside>
      <main>
        <div className="topbar"><div className="mobile-brand"><Bot size={19} /> ApplyPilot</div><div className="connection"><i /> Backend connected</div><button className="avatar" onClick={() => setPage("profile")}>YN</button></div>
        <div className="content">
          {page === "dashboard" && <Dashboard summary={summary} runs={runs} onNavigate={setPage} />}
          {page === "automation" && <Automation settings={settings} saveSettings={saveSettings} activeRun={activeRun} startRun={startRun} aiStatus={aiStatus} />}
          {page === "profile" && <Profile settings={settings} saveSettings={saveSettings} resumeReady={summary.resume_ready} resumeProfile={resumeProfile} refresh={refresh} />}
          {page === "applications" && <Applications applications={applications} filters={filters} setFilters={setFilters} exportExcel={exportExcel} />}
          {page === "runs" && <Runs runs={runs} />}
        </div>
      </main>
      {toast && <button className="toast" onClick={() => setToast("")}>{toast}<X size={14} /></button>}
    </div>
  );
}

createRoot(document.getElementById("root")).render(<React.StrictMode><App /></React.StrictMode>);
