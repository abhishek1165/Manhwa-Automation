const state = {
  selectedProject: null,
  currentJobId: null,
  pollTimer: null,
  activeTab: 'overview',
};

const stages = ['extract', 'notes', 'script', 'scenes', 'narration', 'images', 'metadata', 'motion', 'assemble'];

const el = {
  healthText: document.querySelector('#healthText'),
  refreshProjects: document.querySelector('#refreshProjects'),
  fileInput: document.querySelector('#fileInput'),
  uploadButton: document.querySelector('#uploadButton'),
  sourceInput: document.querySelector('#sourceInput'),
  chapterInput: document.querySelector('#chapterInput'),
  titleInput: document.querySelector('#titleInput'),
  forceInput: document.querySelector('#forceInput'),
  videoInput: document.querySelector('#videoInput'),
  runButton: document.querySelector('#runButton'),
  projectCount: document.querySelector('#projectCount'),
  projectList: document.querySelector('#projectList'),
  projectTitle: document.querySelector('#projectTitle'),
  projectPath: document.querySelector('#projectPath'),
  deleteProjectBtn: document.querySelector('#deleteProjectBtn'),
  stageButtons: document.querySelector('#stageButtons'),
  statusStrip: document.querySelector('#statusStrip'),
  jobStatus: document.querySelector('#jobStatus'),
  logOutput: document.querySelector('#logOutput'),
  overviewTab: document.querySelector('#overviewTab'),
  notesTab: document.querySelector('#notesTab'),
  scriptTab: document.querySelector('#scriptTab'),
  scenesTab: document.querySelector('#scenesTab'),
  filesTab: document.querySelector('#filesTab'),
};

window.addEventListener('DOMContentLoaded', () => {
  bindEvents();
  checkHealth();
  refreshProjects();
  renderStageButtons();
});

function bindEvents() {
  el.refreshProjects.addEventListener('click', refreshProjects);
  el.uploadButton.addEventListener('click', uploadFile);
  el.runButton.addEventListener('click', runPipeline);
  el.deleteProjectBtn.addEventListener('click', () => {
    if (state.selectedProject) deleteProject(state.selectedProject.path);
  });

  document.querySelectorAll('.tab').forEach((button) => {
    button.addEventListener('click', () => {
      state.activeTab = button.dataset.tab;
      document.querySelectorAll('.tab').forEach((tab) => tab.classList.toggle('active', tab === button));
      document.querySelectorAll('.tab-panel').forEach((panel) => panel.classList.remove('active'));
      document.querySelector(`#${state.activeTab}Tab`).classList.add('active');
    });
  });
}

async function checkHealth() {
  try {
    const health = await api('/api/health');
    const ffmpeg = health.ffmpeg_available ? 'FFmpeg ready' : 'FFmpeg missing';
    el.healthText.textContent = `${health.providers.llm}/${health.providers.tts}/${health.providers.image} providers active - ${ffmpeg}`;
    if (!health.ffmpeg_available) el.healthText.classList.add('warning');
  } catch (error) {
    el.healthText.textContent = error.message;
    el.healthText.classList.add('error');
  }
}

async function uploadFile() {
  const file = el.fileInput.files[0];
  if (!file) {
    writeLog('Choose a PDF/TXT file first.');
    return;
  }
  const form = new FormData();
  form.append('file', file);
  el.uploadButton.disabled = true;
  try {
    const response = await fetch('/api/upload', { method: 'POST', body: form });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    el.sourceInput.value = data.path;
    writeLog(`Uploaded ${data.filename}`);
  } catch (error) {
    writeLog(`Upload failed: ${error.message}`);
  } finally {
    el.uploadButton.disabled = false;
  }
}

async function runPipeline() {
  const payload = {
    kind: 'all',
    input: el.sourceInput.value.trim(),
    chapter: Number(el.chapterInput.value || 1),
    title: el.titleInput.value.trim(),
    force: el.forceInput.checked,
    include_video: el.videoInput.checked,
  };
  if (!payload.input || !payload.title) {
    writeLog('Add an input path/URL and title before running.');
    return;
  }
  await startJob(payload);
}

async function runStage(stage) {
  if (!state.selectedProject) {
    writeLog('Select a project first.');
    return;
  }
  await startJob({
    kind: 'stage',
    project: state.selectedProject.path,
    stage,
    force: el.forceInput.checked,
  });
}

async function startJob(payload) {
  setBusy(true);
  writeLog('Starting job...');
  try {
    const response = await fetch('/api/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    state.currentJobId = data.job_id;
    pollJob();
  } catch (error) {
    setBusy(false);
    writeLog(`Could not start job: ${error.message}`);
  }
}

async function pollJob() {
  if (!state.currentJobId) return;
  clearTimeout(state.pollTimer);
  try {
    const job = await api(`/api/jobs/${state.currentJobId}`);
    el.jobStatus.textContent = job.status;
    el.logOutput.textContent = job.logs.length ? job.logs.join('\n') : 'Running...';
    if (job.status === 'complete' || job.status === 'error') {
      setBusy(false);
      await refreshProjects();
      if (job.project_path) await loadProject(job.project_path);
      if (job.status === 'error') writeLog(`${el.logOutput.textContent}\n${job.error}`);
      return;
    }
    state.pollTimer = setTimeout(pollJob, 1200);
  } catch (error) {
    setBusy(false);
    writeLog(`Polling failed: ${error.message}`);
  }
}

async function refreshProjects() {
  try {
    const data = await api('/api/projects');
    el.projectCount.textContent = String(data.projects.length);
    el.projectList.innerHTML = '';
    if (!data.projects.length) {
      el.projectList.innerHTML = '<div class="empty-state">No generated projects yet.</div>';
      return;
    }
    data.projects.forEach((project) => {
      const item = document.createElement('div');
      item.className = 'project-item-wrap';

      const button = document.createElement('button');
      button.className = 'project-item';
      button.innerHTML = `
        <strong>${escapeHtml(project.title)}</strong>
        <span>Chapter ${project.chapter_number || '?'} - ${escapeHtml(project.path)}</span>
      `;
      button.addEventListener('click', () => loadProject(project.path));

      const delBtn = document.createElement('button');
      delBtn.className = 'delete-btn';
      delBtn.title = 'Delete this project';
      delBtn.setAttribute('aria-label', `Delete ${project.title}`);
      delBtn.textContent = '🗑';
      delBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        deleteProject(project.path);
      });

      item.appendChild(button);
      item.appendChild(delBtn);
      el.projectList.appendChild(item);
    });
  } catch (error) {
    el.projectList.innerHTML = `<div class="empty-state error">${escapeHtml(error.message)}</div>`;
  }
}

async function loadProject(projectPath) {
  try {
    const data = await api(`/api/project?path=${encodeURIComponent(projectPath)}`);
    state.selectedProject = data;
    renderProject(data);
  } catch (error) {
    writeLog(`Could not load project: ${error.message}`);
  }
}

function renderProject(project) {
  const manifest = project.manifest || {};
  el.projectTitle.textContent = `${manifest.chapter_title || 'Untitled'} - Chapter ${manifest.chapter_number || '?'}`;
  el.projectPath.textContent = project.path;
  el.deleteProjectBtn.style.display = 'inline-flex';
  renderStatus(manifest.stages || {});
  renderOverview(project);
  renderNotes(project.preview.notes);
  renderScript(project.preview.script);
  renderScenes(project.preview.scenes);
  renderFiles(project.files || []);
}

function renderStageButtons() {
  el.stageButtons.innerHTML = '';
  stages.forEach((stage) => {
    const button = document.createElement('button');
    button.textContent = stage;
    button.title = `Run ${stage}`;
    button.addEventListener('click', () => runStage(stage));
    el.stageButtons.appendChild(button);
  });
}

function renderStatus(stageMap) {
  el.statusStrip.innerHTML = '';
  stages.forEach((stage) => {
    const pill = document.createElement('span');
    const status = stageMap[stage] || stageMap[stage === 'notes' ? 'chapter_notes' : stage] || 'pending';
    pill.className = `pill stage-pill ${status === 'complete' ? 'complete' : ''}`;
    pill.textContent = `${stage}: ${status}`;
    el.statusStrip.appendChild(pill);
  });
}

function renderOverview(project) {
  const preview = project.preview || {};
  const extraction = preview.extraction || {};
  const scenes = Array.isArray(preview.scenes) ? preview.scenes : [];
  const files = project.files || [];
  el.overviewTab.innerHTML = `
    <div class="summary-grid">
      <div class="metric"><span>Pages</span><strong>${extraction.page_count || 0}</strong></div>
      <div class="metric"><span>Scenes</span><strong>${scenes.length}</strong></div>
      <div class="metric"><span>Files</span><strong>${files.length}</strong></div>
    </div>
    <div class="text-box" style="margin-top: 14px;">
      ${renderOutputLinks(project.files || [])}
    </div>
  `;
}

function renderNotes(notes) {
  if (!notes) {
    el.notesTab.innerHTML = '<div class="empty-state">Notes have not been generated yet.</div>';
    return;
  }
  const events = (notes.major_events || []).map((event) => `<li>${escapeHtml(event.summary)}</li>`).join('');
  el.notesTab.innerHTML = `
    <div class="text-box">
      <strong>Short Summary</strong>
      <p>${escapeHtml(notes.short_summary || '')}</p>
      <strong>Major Events</strong>
      <ul>${events}</ul>
    </div>
  `;
}

function renderScript(script) {
  if (!script) {
    el.scriptTab.innerHTML = '<div class="empty-state">Script has not been generated yet.</div>';
    return;
  }
  el.scriptTab.innerHTML = `<div class="text-box">${escapeHtml(script).replaceAll('\n', '<br>')}</div>`;
}

function renderScenes(scenes) {
  if (!Array.isArray(scenes) || !scenes.length) {
    el.scenesTab.innerHTML = '<div class="empty-state">Scenes have not been generated yet.</div>';
    return;
  }
  const rows = scenes.map((scene) => `
    <tr>
      <td>${escapeHtml(scene.scene_id)}</td>
      <td>${escapeHtml(scene.review_status)}</td>
      <td>${escapeHtml(scene.estimated_duration_sec)}s</td>
      <td>${escapeHtml(scene.narration_text)}</td>
      <td>${escapeHtml(scene.image_prompt)}</td>
      <td>${escapeHtml(scene.output_image_path || '')}</td>
    </tr>
  `).join('');
  el.scenesTab.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Scene</th><th>Status</th><th>Time</th><th>Narration</th><th>Prompt</th><th>Image</th></tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

function renderFiles(files) {
  if (!files.length) {
    el.filesTab.innerHTML = '<div class="empty-state">No files found yet.</div>';
    return;
  }
  el.filesTab.innerHTML = `
    <div class="file-list">
      ${files.map((file) => `
        <div class="file-row">
          <a href="/api/file?path=${encodeURIComponent(file.path)}" target="_blank">${escapeHtml(file.relative)}</a>
          <span>${formatBytes(file.size)}</span>
        </div>
      `).join('')}
    </div>
  `;
}

function renderOutputLinks(files) {
  const important = [
    'analysis\\chapter_notes.json',
    'script\\narration.txt',
    'scenes\\scenes.csv',
    'scenes\\image_prompts.csv',
    'metadata\\description.txt',
    'final\\final_video.mp4',
  ];
  const links = important.map((target) => {
    const file = files.find((item) => item.relative.toLowerCase() === target.toLowerCase());
    if (!file) return `<span class="pill">${escapeHtml(target)} missing</span>`;
    return `<a class="pill" href="/api/file?path=${encodeURIComponent(file.path)}" target="_blank">${escapeHtml(target)}</a>`;
  }).join(' ');
  return `<strong>Review files</strong><p>${links}</p>`;
}

async function deleteProject(projectPath) {
  const name = state.selectedProject?.manifest?.chapter_title || projectPath;
  if (!confirm(`Permanently delete "${name}"?\n\nThis cannot be undone.`)) return;
  try {
    const response = await fetch(`/api/project?path=${encodeURIComponent(projectPath)}`, {
      method: 'DELETE',
    });
    if (!response.ok) throw new Error(await response.text());
    writeLog(`Deleted project: ${projectPath}`);
    // Clear main panel if the deleted project was the one being viewed
    if (state.selectedProject?.path === projectPath) {
      state.selectedProject = null;
      el.projectTitle.textContent = 'No project selected';
      el.projectPath.textContent = 'Run a chapter or select one from the list.';
      el.deleteProjectBtn.style.display = 'none';
      el.statusStrip.innerHTML = '';
      el.overviewTab.innerHTML = '';
      el.notesTab.innerHTML = '';
      el.scriptTab.innerHTML = '';
      el.scenesTab.innerHTML = '';
      el.filesTab.innerHTML = '';
    }
    await refreshProjects();
  } catch (error) {
    writeLog(`Delete failed: ${error.message}`);
  }
}

async function api(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function setBusy(isBusy) {
  el.runButton.disabled = isBusy;
  el.uploadButton.disabled = isBusy;
  el.jobStatus.textContent = isBusy ? 'running' : 'idle';
}

function writeLog(message) {
  el.logOutput.textContent = message;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / Math.pow(1024, index);
  return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}
