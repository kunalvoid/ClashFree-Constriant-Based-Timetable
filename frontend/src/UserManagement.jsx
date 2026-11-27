// frontend/src/UserManagement.jsx
// Super Admin User & Access Control Management
// Enables Super Admin to add faculty/dean/HOD accounts, assign role & department scope,
// set initial passwords, and copy/dispatch credentials to users.

import React, { useState, useEffect } from "react";
import * as api from "./api";

const ROLES = [
  { value: "SUPER_ADMIN", label: "Super Admin (Platform Owner)", scope: "global", badgeClass: "role-superadmin" },
  { value: "INSTITUTIONAL_VIEWER", label: "Institutional Viewer (Dean / Principal / Director)", scope: "college", badgeClass: "role-viewer" },
  { value: "HOD", label: "HOD (Head of Department)", scope: "dept", badgeClass: "role-hod" },
  { value: "TIMETABLE_CREATOR", label: "Timetable Creator (Authorized Faculty Scheduler)", scope: "dept", badgeClass: "role-creator" },
  { value: "FACULTY", label: "Faculty (Department Timetable Viewer)", scope: "dept", badgeClass: "role-faculty" },
];

function generateSecurePassword() {
  const chars = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789!@#$%&*";
  let pass = "";
  for (let i = 0; i < 10; i++) {
    pass += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return `Clash#${pass}`;
}

const inputStyle = {
  width: "100%",
  boxSizing: "border-box",
  background: "#f8fafc",
  border: "1px solid #cbd5e1",
  borderRadius: "8px",
  padding: "9px 12px",
  color: "#0f172a",
  fontSize: "0.88rem",
  outline: "none",
};

const labelStyle = {
  display: "block",
  fontSize: "0.78rem",
  fontWeight: 600,
  color: "#334155",
  marginBottom: "6px",
};

export default function UserManagement({ departments, currentUser, onNotify }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const [roleFilter, setRoleFilter] = useState("ALL");

  // Create Form State
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("Assistant Professor");
  const [selectedRole, setSelectedRole] = useState("FACULTY");
  const [selectedDept, setSelectedDept] = useState("CSE");
  const [password, setPassword] = useState(generateSecurePassword());
  const [showPassword, setShowPassword] = useState(false);
  const [creating, setCreating] = useState(false);

  // Recent Provisioned Credentials Banner
  const [recentProvision, setRecentProvision] = useState(null);
  const [copied, setCopied] = useState(false);

  // Modals
  const [resetModalUser, setResetModalUser] = useState(null);
  const [resetPasswordVal, setResetPasswordVal] = useState("");
  const [resetting, setResetting] = useState(false);

  const [editModalUser, setEditModalUser] = useState(null);
  const [editFullName, setEditFullName] = useState("");
  const [editDesignation, setEditDesignation] = useState("");
  const [editRole, setEditRole] = useState("FACULTY");
  const [editDept, setEditDept] = useState("CSE");
  const [editStatus, setEditStatus] = useState("ACTIVE");
  const [savingEdit, setSavingEdit] = useState(false);

  useEffect(() => {
    loadUsers();
  }, []);

  const loadUsers = async () => {
    setLoading(true);
    try {
      const res = await api.fetchUsers();
      if (res && res.users) {
        setUsers(res.users);
      }
    } catch {
      if (onNotify) onNotify("Failed to load user directory", "error");
    } finally {
      setLoading(false);
    }
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    if (!email.trim() || !fullName.trim() || !password.trim()) {
      if (onNotify) onNotify("Email, Full Name, and Password are required.", "error");
      return;
    }

    const roleObj = ROLES.find((r) => r.value === selectedRole);
    const requiresDept = roleObj?.scope === "dept";
    if (requiresDept && !selectedDept) {
      if (onNotify) onNotify("Please select a department for this role.", "error");
      return;
    }

    setCreating(true);
    try {
      const payload = {
        email: email.trim().toLowerCase(),
        full_name: fullName.trim(),
        designation: designation.trim(),
        role: selectedRole,
        department: requiresDept ? selectedDept : null,
        password: password.trim(),
      };

      const res = await api.createUser(payload);
      if (res.success) {
        if (onNotify) onNotify(`User account created for ${fullName}!`, "success");
        setRecentProvision({
          email: payload.email,
          password: payload.password,
          fullName: payload.full_name,
          role: payload.role,
          department: requiresDept ? selectedDept : "College-Wide / All",
          designation: payload.designation,
        });

        setEmail("");
        setFullName("");
        setDesignation("Assistant Professor");
        setPassword(generateSecurePassword());
        loadUsers();
      } else {
        if (onNotify) onNotify(res.error || "Failed to create user", "error");
      }
    } catch {
      if (onNotify) onNotify("Network error while creating user", "error");
    } finally {
      setCreating(false);
    }
  };

  const copyCredentials = (cred) => {
    const text = `ClashFree Timetable Portal - User Credentials
------------------------------------------------
Full Name: ${cred.fullName || cred.full_name || ""}
Email: ${cred.email}
Password: ${cred.password}
Role: ${cred.role}
Scope: ${cred.department || "All Departments"}
Login URL: ${window.location.origin}`;

    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 3000);
      if (onNotify) onNotify("Credentials copied to clipboard!", "success");
    });
  };

  const handleOpenResetModal = (user) => {
    setResetModalUser(user);
    setResetPasswordVal(generateSecurePassword());
  };

  const handleConfirmResetPassword = async () => {
    if (!resetModalUser || !resetPasswordVal.trim()) return;
    setResetting(true);
    try {
      const res = await api.adminResetPassword(resetModalUser.id, resetPasswordVal.trim());
      if (res.success) {
        if (onNotify) onNotify(`Password reset for ${resetModalUser.full_name}`, "success");
        setRecentProvision({
          email: resetModalUser.email,
          password: resetPasswordVal.trim(),
          fullName: resetModalUser.full_name,
          role: resetModalUser.primary_role,
          department: resetModalUser.primary_department || "College-Wide",
          designation: resetModalUser.designation,
        });
        setResetModalUser(null);
      } else {
        if (onNotify) onNotify(res.error || "Failed to reset password", "error");
      }
    } catch {
      if (onNotify) onNotify("Error resetting password", "error");
    } finally {
      setResetting(false);
    }
  };

  const handleOpenEditModal = (user) => {
    setEditModalUser(user);
    setEditFullName(user.full_name || "");
    setEditDesignation(user.designation || "");
    setEditRole(user.primary_role || "FACULTY");
    setEditDept(user.primary_department || (departments[0]?.code || "CSE"));
    setEditStatus(user.account_status || "ACTIVE");
  };

  const handleSaveEdit = async () => {
    if (!editModalUser) return;
    setSavingEdit(true);
    try {
      const roleObj = ROLES.find((r) => r.value === editRole);
      const requiresDept = roleObj?.scope === "dept";
      const payload = {
        full_name: editFullName.trim(),
        designation: editDesignation.trim(),
        role: editRole,
        department: requiresDept ? editDept : null,
        account_status: editStatus,
      };
      const res = await api.updateUser(editModalUser.id, payload);
      if (res.success) {
        if (onNotify) onNotify("User access updated successfully", "success");
        setEditModalUser(null);
        loadUsers();
      } else {
        if (onNotify) onNotify(res.error || "Failed to update user", "error");
      }
    } catch {
      if (onNotify) onNotify("Error updating user", "error");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDeleteUser = async (user) => {
    if (String(user.id) === String(currentUser?.id)) {
      if (onNotify) onNotify("You cannot delete your own Super Admin account.", "error");
      return;
    }
    if (!window.confirm(`Are you sure you want to permanently delete account: ${user.full_name} (${user.email})?`)) {
      return;
    }
    try {
      const res = await api.deleteUser(user.id);
      if (res.success) {
        if (onNotify) onNotify(`Account ${user.email} removed`, "success");
        loadUsers();
      } else {
        if (onNotify) onNotify(res.error || "Failed to delete user", "error");
      }
    } catch {
      if (onNotify) onNotify("Error deleting user account", "error");
    }
  };

  const filteredUsers = users.filter((u) => {
    const term = searchTerm.toLowerCase();
    const matchesSearch =
      (u.full_name || "").toLowerCase().includes(term) ||
      (u.email || "").toLowerCase().includes(term) ||
      (u.designation || "").toLowerCase().includes(term) ||
      (u.primary_department || "").toLowerCase().includes(term);

    const matchesRole = roleFilter === "ALL" || u.primary_role === roleFilter;
    return matchesSearch && matchesRole;
  });

  const requiresDepartment = ROLES.find((r) => r.value === selectedRole)?.scope === "dept";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      {/* Page Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "12px" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.35rem", fontWeight: 700, color: "#0f172a" }}>
            🛡️ User & Access Control Management
          </h2>
          <p style={{ margin: "4px 0 0", color: "#64748b", fontSize: "0.88rem" }}>
            Create faculty, dean, and HOD accounts, assign RBAC access scope, set initial credentials, and share them securely.
          </p>
        </div>
        <span
          style={{
            fontSize: "0.85rem",
            color: "#6d28d9",
            background: "#f3e8ff",
            padding: "6px 14px",
            borderRadius: "16px",
            border: "1px solid #d8b4fe",
            fontWeight: 600,
          }}
        >
          Total Users: <strong>{users.length}</strong>
        </span>
      </div>

      {/* Recent Provision Banner */}
      {recentProvision && (
        <div
          style={{
            background: "#faf5ff",
            border: "1px solid #9333ea",
            borderRadius: "12px",
            padding: "16px 20px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: "16px",
          }}
        >
          <div>
            <div style={{ fontWeight: 700, color: "#581c87", fontSize: "0.95rem", display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              <span>✅ Credentials Ready to Share</span>
              <span style={{ fontSize: "0.75rem", background: "#7e22ce", color: "#fff", padding: "2px 8px", borderRadius: "10px" }}>
                {recentProvision.role}
              </span>
            </div>
            <div style={{ marginTop: "6px", fontSize: "0.85rem", color: "#334155" }}>
              User: <strong>{recentProvision.fullName}</strong> ({recentProvision.email}) &bull; Password:{" "}
              <code style={{ background: "#ede9fe", padding: "2px 8px", borderRadius: "4px", color: "#5b21b6", fontWeight: 700 }}>
                {recentProvision.password}
              </code>{" "}
              &bull; Scope: <strong>{recentProvision.department}</strong>
            </div>
          </div>
          <div style={{ display: "flex", gap: "10px" }}>
            <button
              type="button"
              onClick={() => copyCredentials(recentProvision)}
              style={{
                background: copied ? "#10b981" : "#7c3aed",
                color: "#fff",
                border: "none",
                borderRadius: "8px",
                padding: "8px 16px",
                fontWeight: 600,
                fontSize: "0.84rem",
                cursor: "pointer",
              }}
            >
              {copied ? "✓ Copied!" : "📋 Copy Login Credentials"}
            </button>
            <button
              type="button"
              onClick={() => setRecentProvision(null)}
              style={{
                background: "#fff",
                color: "#475569",
                border: "1px solid #cbd5e1",
                borderRadius: "8px",
                padding: "8px 12px",
                fontSize: "0.84rem",
                cursor: "pointer",
              }}
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Section 1: Add New User Form */}
      <div className="card">
        <h3 style={{ margin: "0 0 6px 0", fontSize: "1.08rem", fontWeight: 700, color: "#0f172a" }}>
          ➕ Add New User & Provision Access
        </h3>
        <p style={{ margin: "0 0 18px 0", fontSize: "0.84rem", color: "#64748b" }}>
          Enter the person's official email (faculty, dean, HOD, or coordinator), assign their role and department, and set their initial password.
        </p>

        <form onSubmit={handleCreateUser}>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
              gap: "16px",
              marginBottom: "18px",
            }}
          >
            <div>
              <label style={labelStyle}>Email Address *</label>
              <input
                type="email"
                placeholder="e.g. dean.sharma@college.edu"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                style={inputStyle}
              />
            </div>

            <div>
              <label style={labelStyle}>Full Name *</label>
              <input
                type="text"
                placeholder="e.g. Dr. Rajesh Sharma"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
                style={inputStyle}
              />
            </div>

            <div>
              <label style={labelStyle}>Designation</label>
              <input
                type="text"
                placeholder="e.g. Dean of Academics, Professor & HOD"
                value={designation}
                onChange={(e) => setDesignation(e.target.value)}
                style={inputStyle}
              />
            </div>

            <div>
              <label style={labelStyle}>Assigned Role *</label>
              <select
                value={selectedRole}
                onChange={(e) => setSelectedRole(e.target.value)}
                style={inputStyle}
              >
                {ROLES.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label style={labelStyle}>
                Department Scope {requiresDepartment ? "*" : "(College-Wide / Global)"}
              </label>
              <select
                value={selectedDept}
                onChange={(e) => setSelectedDept(e.target.value)}
                disabled={!requiresDepartment}
                style={{
                  ...inputStyle,
                  background: requiresDepartment ? "#f8fafc" : "#f1f5f9",
                  color: requiresDepartment ? "#0f172a" : "#94a3b8",
                }}
              >
                {!requiresDepartment && <option value="">College-Wide / All Departments</option>}
                {departments.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.code} - {d.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
                <label style={{ ...labelStyle, marginBottom: 0 }}>Set Initial Password *</label>
                <button
                  type="button"
                  onClick={() => setPassword(generateSecurePassword())}
                  style={{
                    background: "none",
                    border: "none",
                    color: "#7c3aed",
                    fontSize: "0.76rem",
                    fontWeight: 700,
                    cursor: "pointer",
                    padding: 0,
                  }}
                >
                  ⚡ Generate
                </button>
              </div>
              <div style={{ position: "relative" }}>
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  placeholder="Set initial password"
                  style={{
                    ...inputStyle,
                    paddingRight: "40px",
                    fontFamily: showPassword ? "inherit" : "monospace",
                  }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  style={{
                    position: "absolute",
                    right: "10px",
                    top: "50%",
                    transform: "translateY(-50%)",
                    background: "none",
                    border: "none",
                    fontSize: "0.9rem",
                    cursor: "pointer",
                  }}
                  title={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? "🙈" : "👁️"}
                </button>
              </div>
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button
              type="submit"
              disabled={creating}
              style={{
                background: "linear-gradient(135deg, #7c3aed 0%, #6366f1 100%)",
                color: "#ffffff",
                border: "none",
                borderRadius: "8px",
                padding: "10px 22px",
                fontWeight: 600,
                fontSize: "0.88rem",
                cursor: creating ? "not-allowed" : "pointer",
                boxShadow: "0 2px 8px rgba(124, 58, 237, 0.25)",
              }}
            >
              {creating ? "Creating Account..." : "✨ Create Account & Assign Scope"}
            </button>
          </div>
        </form>
      </div>

      {/* Section 2: User Directory */}
      <div className="card" style={{ padding: 0, overflow: "hidden" }}>
        <div
          style={{
            padding: "16px 20px",
            borderBottom: "1px solid #e2e8f0",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "12px",
            background: "#f8fafc",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "8px", flex: 1, minWidth: "220px", background: "#fff", border: "1px solid #cbd5e1", borderRadius: "8px", padding: "6px 12px" }}>
            <span style={{ color: "#64748b" }}>🔍</span>
            <input
              type="text"
              placeholder="Search by name, email, designation, or department..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              style={{
                width: "100%",
                background: "transparent",
                border: "none",
                color: "#0f172a",
                fontSize: "0.86rem",
                outline: "none",
              }}
            />
          </div>

          <div style={{ display: "flex", gap: "10px", alignItems: "center", flexWrap: "wrap" }}>
            <span style={{ fontSize: "0.8rem", color: "#64748b", fontWeight: 600 }}>Role:</span>
            <select
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              style={{
                background: "#fff",
                border: "1px solid #cbd5e1",
                borderRadius: "6px",
                padding: "6px 10px",
                color: "#0f172a",
                fontSize: "0.82rem",
              }}
            >
              <option value="ALL">All Roles</option>
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.value}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={loadUsers}
              style={{
                background: "#fff",
                border: "1px solid #cbd5e1",
                borderRadius: "6px",
                padding: "6px 12px",
                color: "#334155",
                fontSize: "0.82rem",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              🔄 Refresh
            </button>
          </div>
        </div>

        {loading ? (
          <div style={{ padding: "40px", textAlign: "center", color: "#64748b" }}>
            Loading user access directory...
          </div>
        ) : filteredUsers.length === 0 ? (
          <div style={{ padding: "40px", textAlign: "center", color: "#64748b" }}>
            No user accounts found matching your filter criteria.
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", textAlign: "left", fontSize: "0.86rem" }}>
              <thead>
                <tr style={{ background: "#f1f5f9", color: "#475569", fontSize: "0.76rem", textTransform: "uppercase", borderBottom: "1px solid #e2e8f0" }}>
                  <th style={{ padding: "12px 16px" }}>User</th>
                  <th style={{ padding: "12px 16px" }}>Designation</th>
                  <th style={{ padding: "12px 16px" }}>Role</th>
                  <th style={{ padding: "12px 16px" }}>Scope</th>
                  <th style={{ padding: "12px 16px" }}>Status</th>
                  <th style={{ padding: "12px 16px", textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredUsers.map((u, idx) => {
                  const roleObj = ROLES.find((r) => r.value === u.primary_role);
                  const isSelf = String(u.id) === String(currentUser?.id);

                  return (
                    <tr
                      key={u.id || idx}
                      style={{
                        borderBottom: "1px solid #e2e8f0",
                        background: idx % 2 === 0 ? "#ffffff" : "#f8fafc",
                      }}
                    >
                      <td style={{ padding: "12px 16px" }}>
                        <div style={{ fontWeight: 600, color: "#0f172a" }}>
                          {u.full_name} {isSelf && <span style={{ fontSize: "0.72rem", color: "#7c3aed" }}>(You)</span>}
                        </div>
                        <div style={{ fontSize: "0.78rem", color: "#64748b", fontFamily: "monospace" }}>{u.email}</div>
                      </td>

                      <td style={{ padding: "12px 16px", color: "#334155" }}>
                        {u.designation || "—"}
                      </td>

                      <td style={{ padding: "12px 16px" }}>
                        <span className={`user-role-pill ${roleObj?.badgeClass || "role-faculty"}`}>
                          {u.primary_role}
                        </span>
                      </td>

                      <td style={{ padding: "12px 16px" }}>
                        {u.primary_department ? (
                          <span style={{ background: "#eff6ff", color: "#1d4ed8", border: "1px solid #bfdbfe", padding: "2px 8px", borderRadius: "6px", fontSize: "0.76rem", fontWeight: 600 }}>
                            Dept: {u.primary_department}
                          </span>
                        ) : (
                          <span style={{ color: "#64748b", fontSize: "0.78rem", fontWeight: 500 }}>College-Wide</span>
                        )}
                      </td>

                      <td style={{ padding: "12px 16px" }}>
                        <span
                          style={{
                            fontSize: "0.72rem",
                            fontWeight: 700,
                            padding: "2px 8px",
                            borderRadius: "10px",
                            background: u.account_status === "ACTIVE" ? "#dcfce7" : "#fee2e2",
                            color: u.account_status === "ACTIVE" ? "#15803d" : "#b91c1c",
                          }}
                        >
                          {u.account_status || "ACTIVE"}
                        </span>
                      </td>

                      <td style={{ padding: "12px 16px", textAlign: "right" }}>
                        <div style={{ display: "flex", gap: "8px", justifyContent: "flex-end" }}>
                          <button
                            type="button"
                            onClick={() => handleOpenResetModal(u)}
                            title="Reset password and copy new credentials"
                            style={{
                              background: "#f1f5f9",
                              color: "#334155",
                              border: "1px solid #cbd5e1",
                              borderRadius: "6px",
                              padding: "4px 10px",
                              fontSize: "0.78rem",
                              fontWeight: 600,
                              cursor: "pointer",
                            }}
                          >
                            🔑 Password
                          </button>

                          <button
                            type="button"
                            onClick={() => handleOpenEditModal(u)}
                            title="Edit Role & Scope"
                            style={{
                              background: "#eff6ff",
                              color: "#1d4ed8",
                              border: "1px solid #bfdbfe",
                              borderRadius: "6px",
                              padding: "4px 10px",
                              fontSize: "0.78rem",
                              fontWeight: 600,
                              cursor: "pointer",
                            }}
                          >
                            ✏️ Edit
                          </button>

                          {!isSelf && (
                            <button
                              type="button"
                              onClick={() => handleDeleteUser(u)}
                              title="Delete Account"
                              style={{
                                background: "#fef2f2",
                                color: "#dc2626",
                                border: "1px solid #fecaca",
                                borderRadius: "6px",
                                padding: "4px 10px",
                                fontSize: "0.78rem",
                                cursor: "pointer",
                              }}
                            >
                              🗑️
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Reset Password Modal */}
      {resetModalUser && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.55)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "16px",
            zIndex: 9999,
          }}
        >
          <div
            style={{
              background: "#ffffff",
              border: "1px solid #9333ea",
              borderRadius: "14px",
              padding: "24px",
              width: "100%",
              maxWidth: "460px",
              boxShadow: "0 20px 40px rgba(15, 23, 42, 0.2)",
            }}
          >
            <h3 style={{ margin: "0 0 8px 0", color: "#0f172a", fontSize: "1.1rem" }}>
              🔑 Reset Password for {resetModalUser.full_name}
            </h3>
            <p style={{ margin: "0 0 16px 0", fontSize: "0.85rem", color: "#64748b" }}>
              Enter or generate a new password for <strong>{resetModalUser.email}</strong>. Once saved, you can copy the updated credentials to share with them.
            </p>

            <div style={{ marginBottom: "20px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
                <label style={{ ...labelStyle, marginBottom: 0 }}>New Password</label>
                <button
                  type="button"
                  onClick={() => setResetPasswordVal(generateSecurePassword())}
                  style={{
                    background: "none",
                    border: "none",
                    color: "#7c3aed",
                    fontSize: "0.76rem",
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  ⚡ Generate
                </button>
              </div>
              <input
                type="text"
                value={resetPasswordVal}
                onChange={(e) => setResetPasswordVal(e.target.value)}
                style={{ ...inputStyle, fontFamily: "monospace" }}
              />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
              <button
                type="button"
                onClick={() => setResetModalUser(null)}
                style={{
                  background: "#f1f5f9",
                  color: "#475569",
                  border: "1px solid #cbd5e1",
                  borderRadius: "8px",
                  padding: "8px 16px",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={resetting || !resetPasswordVal.trim()}
                onClick={handleConfirmResetPassword}
                style={{
                  background: "linear-gradient(135deg, #7c3aed 0%, #6366f1 100%)",
                  color: "#ffffff",
                  border: "none",
                  borderRadius: "8px",
                  padding: "8px 18px",
                  fontWeight: 600,
                  cursor: resetting ? "not-allowed" : "pointer",
                }}
              >
                {resetting ? "Resetting..." : "Save & Generate Credentials"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit User Modal */}
      {editModalUser && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.55)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "16px",
            zIndex: 9999,
          }}
        >
          <div
            style={{
              background: "#ffffff",
              border: "1px solid #3b82f6",
              borderRadius: "14px",
              padding: "24px",
              width: "100%",
              maxWidth: "520px",
              boxShadow: "0 20px 40px rgba(15, 23, 42, 0.2)",
            }}
          >
            <h3 style={{ margin: "0 0 8px 0", color: "#0f172a", fontSize: "1.1rem" }}>
              ✏️ Edit Access & Role: {editModalUser.email}
            </h3>
            <p style={{ margin: "0 0 16px 0", fontSize: "0.85rem", color: "#64748b" }}>
              Update designation, role permissions, department scope, and account status.
            </p>

            <div style={{ display: "grid", gap: "14px", marginBottom: "20px" }}>
              <div>
                <label style={labelStyle}>Full Name</label>
                <input
                  type="text"
                  value={editFullName}
                  onChange={(e) => setEditFullName(e.target.value)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label style={labelStyle}>Designation</label>
                <input
                  type="text"
                  value={editDesignation}
                  onChange={(e) => setEditDesignation(e.target.value)}
                  style={inputStyle}
                />
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
                <div>
                  <label style={labelStyle}>Role</label>
                  <select
                    value={editRole}
                    onChange={(e) => setEditRole(e.target.value)}
                    style={inputStyle}
                  >
                    {ROLES.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.value}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label style={labelStyle}>Department Scope</label>
                  <select
                    value={editDept}
                    onChange={(e) => setEditDept(e.target.value)}
                    disabled={ROLES.find((r) => r.value === editRole)?.scope !== "dept"}
                    style={inputStyle}
                  >
                    {departments.map((d) => (
                      <option key={d.code} value={d.code}>
                        {d.code}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label style={labelStyle}>Account Status</label>
                <select
                  value={editStatus}
                  onChange={(e) => setEditStatus(e.target.value)}
                  style={inputStyle}
                >
                  <option value="ACTIVE">ACTIVE (Can log in)</option>
                  <option value="SUSPENDED">SUSPENDED (Access blocked)</option>
                </select>
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
              <button
                type="button"
                onClick={() => setEditModalUser(null)}
                style={{
                  background: "#f1f5f9",
                  color: "#475569",
                  border: "1px solid #cbd5e1",
                  borderRadius: "8px",
                  padding: "8px 16px",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={savingEdit}
                onClick={handleSaveEdit}
                style={{
                  background: "#2563eb",
                  color: "#ffffff",
                  border: "none",
                  borderRadius: "8px",
                  padding: "8px 18px",
                  fontWeight: 600,
                  cursor: savingEdit ? "not-allowed" : "pointer",
                }}
              >
                {savingEdit ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
