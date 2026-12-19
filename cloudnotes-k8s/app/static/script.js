const notesEl = document.querySelector("#notes");
const countEl = document.querySelector("#count");
const form = document.querySelector("#note-form");

async function loadNotes() {
  notesEl.innerHTML = '<p class="empty">Loading...</p>';
  try {
    const response = await fetch("/api/notes");
    if (!response.ok) throw new Error("Could not load notes");
    const notes = await response.json();
    countEl.textContent = notes.length;
    if (!notes.length) {
      notesEl.innerHTML = '<p class="empty">No notes yet. Add your first idea above.</p>';
      return;
    }
    notesEl.innerHTML = "";
    notes.forEach(note => {
      const card = document.createElement("article");
      card.className = "note";
      const title = document.createElement("h3");
      title.textContent = note.title;
      const content = document.createElement("p");
      content.textContent = note.content || "No additional details.";
      const date = document.createElement("small");
      date.textContent = new Date(note.created_at).toLocaleString();
      const remove = document.createElement("button");
      remove.textContent = "Delete note";
      remove.addEventListener("click", () => deleteNote(note.id));
      card.append(title, content, date, remove);
      notesEl.append(card);
    });
  } catch (error) {
    notesEl.innerHTML = `<p class="empty">${error.message}. Check the API and database.</p>`;
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch("/api/notes", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        title: document.querySelector("#title").value.trim(),
        content: document.querySelector("#content").value.trim()
      })
    });
    if (!response.ok) throw new Error("Could not save note");
    form.reset();
    await loadNotes();
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
  }
});

async function deleteNote(id) {
  if (!confirm("Delete this note?")) return;
  const response = await fetch(`/api/notes/${id}`, {method: "DELETE"});
  if (!response.ok) return alert("Could not delete note");
  loadNotes();
}

document.querySelector("#refresh").addEventListener("click", loadNotes);
loadNotes();
