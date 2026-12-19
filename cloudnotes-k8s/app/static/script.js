const notesEl = document.querySelector("#notes");
const countEl = document.querySelector("#count");
const form = document.querySelector("#note-form");
const alertEl = document.querySelector("#workspace-alert");
const userMenuEl = document.querySelector("#user-menu");
const userAvatarEl = document.querySelector("#user-avatar");
const userNameEl = document.querySelector("#user-name");
const userEmailEl = document.querySelector("#user-email");
const logoutBtn = document.querySelector("#logout-btn");

function showWorkspaceAlert(message, type = "error") {
  alertEl.textContent = message;
  alertEl.className = `alert alert-${type}`;
  alertEl.hidden = false;
}

function hideWorkspaceAlert() {
  alertEl.hidden = true;
  alertEl.textContent = "";
}

function redirectToLogin(reason = "expired") {
  window.location.replace(`/login?session=${encodeURIComponent(reason)}`);
}

function getInitials(fullName) {
  const parts = (fullName || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0][0].toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function renderEmptyState(message) {
  notesEl.innerHTML = "";
  const p = document.createElement("p");
  p.className = "empty";
  p.textContent = message;
  notesEl.append(p);
}

async function apiFetch(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 401) {
    redirectToLogin("expired");
    throw new Error("Session expired");
  }
  return response;
}

function extractErrorMessage(data, fallback) {
  if (!data) return fallback;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    return (data.detail[0].msg || fallback).replace(/^Value error,\s*/i, "");
  }
  return fallback;
}

async function loadCurrentUser() {
  try {
    const response = await apiFetch("/api/auth/me");
    if (!response.ok) throw new Error("Could not load user profile");
    const user = await response.json();
    userNameEl.textContent = user.full_name;
    userEmailEl.textContent = user.email;
    userAvatarEl.textContent = getInitials(user.full_name);
    userMenuEl.hidden = false;
    return true;
  } catch {
    return false;
  }
}

async function loadNotes() {
  renderEmptyState("Loading...");
  try {
    const response = await apiFetch("/api/notes");
    if (!response.ok) throw new Error("Could not load notes");
    const notes = await response.json();
    countEl.textContent = notes.length;
    if (!notes.length) {
      renderEmptyState("No notes yet. Add your first private note above.");
      return;
    }
    notesEl.innerHTML = "";
    notes.forEach((note) => {
      const card = document.createElement("article");
      card.className = "note";
      const title = document.createElement("h3");
      title.textContent = note.title;
      const content = document.createElement("p");
      content.textContent = note.content || "No additional details.";
      const date = document.createElement("small");
      date.textContent = new Date(note.created_at).toLocaleString();
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Delete note";
      remove.addEventListener("click", () => deleteNote(note.id));
      card.append(title, content, date, remove);
      notesEl.append(card);
    });
  } catch (error) {
    if (error.message !== "Session expired") {
      renderEmptyState(`${error.message}. Check the API and database.`);
    }
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideWorkspaceAlert();

  const titleInput = document.querySelector("#title");
  const contentInput = document.querySelector("#content");
  const title = titleInput.value.trim();
  const content = contentInput.value.trim();

  if (!title) {
    showWorkspaceAlert("Please enter a note title.");
    titleInput.focus();
    return;
  }

  const button = form.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    const response = await apiFetch("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, content }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(extractErrorMessage(data, "Could not save note."));
    }
    form.reset();
    await loadNotes();
  } catch (error) {
    if (error.message !== "Session expired") {
      showWorkspaceAlert(error.message);
    }
  } finally {
    button.disabled = false;
  }
});

async function deleteNote(id) {
  hideWorkspaceAlert();
  if (!confirm("Delete this note?")) return;
  try {
    const response = await apiFetch(`/api/notes/${id}`, { method: "DELETE" });
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(extractErrorMessage(data, "Could not delete note."));
    }
    await loadNotes();
  } catch (error) {
    if (error.message !== "Session expired") {
      showWorkspaceAlert(error.message);
    }
  }
}

logoutBtn.addEventListener("click", async () => {
  logoutBtn.disabled = true;
  logoutBtn.textContent = "Signing out...";
  try {
    await fetch("/api/auth/logout", { method: "POST" });
  } finally {
    window.location.replace("/login?logout=1");
  }
});

document.querySelector("#refresh").addEventListener("click", loadNotes);

(async () => {
  const ok = await loadCurrentUser();
  if (ok) {
    await loadNotes();
  }
})();
