// frontend/src/PublicTimetablePage.jsx
// Read-Only Student & Public Division Timetable View
// Accessible via shareable campus link (?public_timetable=1&department=...&division=...) without login.

import React, { useEffect, useState } from "react";
import * as api from "./api";
import { formatTime12Hour } from "./App";

export default function PublicTimetablePage({ department, division, year, semester, onStaffLogin }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api.fetchPublicTimetable(department, division, year, semester)
      .then((res) => {
        if (cancelled) return;
        if (res && res.success) {
          setData(res);
        } else {
          setError(res?.error || "Could not load published timetable.");
        }
      })
      .catch(() => {
        if (!cancelled) setError("Could not connect to ClashFree server.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [department, division, year, semester]);

  const timeSlots = data?.time_slots || [];
  const sessions = data?.sessions || [];
  const facultyMap = data?.faculty_map || {};
  const workingDays = data?.time_settings?.working_days || ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];

  const orderedSlots = (() => {
    const seen = new Set();
    const res = [];
    const sorted = [...timeSlots].sort((a, b) => (a.order_index || 0) - (b.order_index || 0));
    for (const s of sorted) {
      const p12 = formatTime12Hour(s.period);
      if (!seen.has(p12)) {
        seen.add(p12);
        res.push({ ...s, displayPeriod: p12 });
      }
    }
    return res;
  })();

  const isSessionInSlot = (t, day, slot) => {
    if (t.day !== day) return false;
    if (t.period === slot.period || formatTime12Hour(t.period) === slot.displayPeriod) return true;
    if (Array.isArray(t.periods) && t.periods.length > 0) {
      return t.periods.some(
        (p) => p === slot.period || formatTime12Hour(p) === slot.displayPeriod || formatTime12Hour(p) === formatTime12Hour(slot.period)
      );
    }
    return false;
  };

  return (
    <div style={{ minHeight: "100vh", background: "#f8fafc", padding: "24px 16px" }}>
      <div style={{ maxWidth: "1200px", margin: "0 auto" }}>
        {/* Top Bar */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "12px",
            marginBottom: "20px",
            background: "#fff",
            padding: "14px 20px",
            borderRadius: "12px",
            border: "1px solid #e2e8f0",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <span style={{ fontSize: "1.4rem" }}>⏰</span>
            <div>
              <div style={{ fontWeight: 800, color: "#0f172a", fontSize: "1.05rem" }}>
                ClashFree Student Timetable Portal
              </div>
              <div style={{ fontSize: "0.8rem", color: "#64748b" }}>
                Department: <strong>{department}</strong>
                {division ? ` • Division ${division}` : ""}
                {data?.active_version ? ` • ${data.active_version}` : ""}
              </div>
            </div>
          </div>

          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
            <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
              🖨️ Print / Save PDF
            </button>
            <button type="button" className="btn" onClick={onStaffLogin}>
              🔐 Staff Sign In
            </button>
          </div>
        </div>

        {loading ? (
          <div className="card" style={{ textAlign: "center", padding: "48px", color: "#64748b" }}>
            Loading published class timetable...
          </div>
        ) : error ? (
          <div className="card" style={{ textAlign: "center", padding: "40px", color: "#dc2626" }}>
            {error}
          </div>
        ) : (
          <div className="college-container">
            <div className="college-header">
              <h2>CLASS TIME TABLE (ACADEMIC YEAR 2026 - 2027)</h2>
              <h3>Department of {department}</h3>
              <div className="academic-year-tag">
                {division ? `Division ${division}` : "Published Schedule"} {year ? `• ${year}` : ""} {semester ? `• ${semester}` : ""}
              </div>
            </div>

            {sessions.length === 0 ? (
              <div style={{ textAlign: "center", padding: "36px", color: "#64748b" }}>
                No classes have been published for this selection yet.
              </div>
            ) : (
              <div className="college-table-wrapper">
                <table className="college-table">
                  <thead>
                    <tr>
                      <th style={{ width: "90px" }}>Day / Time</th>
                      {orderedSlots.map((slot, idx) => (
                        <th key={idx} style={{ minWidth: slot.type === "TEACHING" ? "115px" : "42px" }}>
                          <div style={{ fontWeight: 700, fontSize: "0.84rem", whiteSpace: "nowrap" }}>
                            {slot.period}
                          </div>
                          <div style={{ fontSize: "0.74rem", opacity: 0.85, fontWeight: 500 }}>
                            {slot.displayPeriod}
                          </div>
                          <span className="th-period-time">
                            {slot.type === "LUNCH" ? "LUNCH" : slot.type === "SHORT_BREAK" ? "BREAK" : "LECTURE"}
                          </span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {workingDays.map((day, dIdx) => (
                      <tr key={day}>
                        <td className="cell-day">{day.toUpperCase().slice(0, 3)}</td>
                        {orderedSlots.map((slot, sIdx) => {
                          if (slot.type === "SHORT_BREAK" || slot.type === "LUNCH") {
                            if (dIdx === 0) {
                              return (
                                <td key={sIdx} rowSpan={workingDays.length} className="break-col">
                                  {slot.type === "LUNCH" ? "L U N C H" : "B R E A K"}
                                </td>
                              );
                            }
                            return null;
                          }

                          const slotSessions = sessions.filter((t) => isSessionInSlot(t, day, slot));
                          if (!slotSessions.length) {
                            return <td key={sIdx} style={{ color: "#cbd5e1" }}>-</td>;
                          }

                          if (slotSessions[0].is_lab) {
                            return (
                              <td key={sIdx} style={{ padding: 0 }}>
                                <div className="cell-lab-container">
                                  {slotSessions.map((ls, bIdx) => (
                                    <div key={bIdx} className="cell-lab-batch">
                                      <span className="batch-tag">{ls.batch || `B${bIdx + 1}`}</span>
                                      <span className="course-tag">{ls.subject}</span>
                                      <span className="fac-tag">{facultyMap[ls.faculty_code] || ls.faculty_code}</span>
                                      <span className="room-tag">{ls.room}</span>
                                    </div>
                                  ))}
                                </div>
                              </td>
                            );
                          }

                          const s = slotSessions[0];
                          return (
                            <td key={sIdx}>
                              <div className="cell-lecture">
                                <span className="course-tag">{s.subject}</span>
                                <span className="fac-tag">{facultyMap[s.faculty_code] || s.faculty_code}</span>
                                <span className="room-tag">{s.room}</span>
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
