'use strict';

const state = { projects: [], assets: [], selectedProject: null, selectedAsset: null, config: null };

function byId(id) { return document.getElementById(id); }

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function formatMs(value) {
  if (!Number.isFinite(Number(value))) return '—';
  const total = Math.max(0, Math.round(Number(value) / 100) / 10);
  const minutes = Math.floor(total / 60);
  const seconds = (total % 60).toFixed(1).padStart(4, '0');
  return `${String(minutes).padStart(2, '0')}:${seconds}`;
}

function formatBytes(value) {
  if (!Number.isFinite(Number(value))) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  let size = Number(value);
  let index = 0;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
  return `${size.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

async function getJson(url) {
  const response = await fetch(url, { headers: { accept: 'application/json' } });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(payload?.error?.message || `HTTP ${response.status}`);
    error.code = payload?.error?.code;
    error.status = response.status;
    throw error;
  }
  return payload;
}

function setLoadState(text, isError = false) {
  const node = byId('load-state');
  node.textContent = text;
  node.style.color = isError ? 'var(--danger)' : '';
}

function fillSelect(select, rows, valueKey, label) {
  select.replaceChildren();
  for (const row of rows) {
    const option = document.createElement('option');
    option.value = row[valueKey];
    option.textContent = label(row);
    select.append(option);
  }
}

function statusLabel(analysis) {
  if (!analysis) return '未分析';
  if (analysis.semanticStatus === 'complete') return '语义完成';
  if (analysis.semanticStatus === 'partial') return '部分语义';
  if (analysis.semanticStatus === 'failed') return '语义失败';
  if (analysis.semanticStatus === 'cancelled') return '已取消';
  return '仅本地分析';
}

function statusClass(analysis) {
  if (!analysis) return '';
  if (analysis.semanticStatus === 'complete') return 'complete';
  if (analysis.semanticStatus === 'failed' || analysis.semanticStatus === 'cancelled') return 'failed';
  if (analysis.semanticStatus === 'partial') return 'partial';
  return '';
}

function addShotLine(parent, label, value) {
  if (value === null || value === undefined || value === '') return;
  const line = el('div', 'shot-line');
  line.append(el('span', null, label), el('div', null, value));
  parent.append(line);
}

function renderShot(segment, analysis) {
  const card = el('article', 'shot-card');
  const head = el('div', 'shot-head');
  head.append(
    el('span', 'shot-id', segment.shotId),
    el('span', 'timecode', `${formatMs(segment.startMs)} – ${formatMs(segment.endMs)}`),
  );
  const img = el('img', 'shot-thumb');
  img.loading = 'lazy';
  img.alt = `${segment.shotId} 关键帧`;
  img.src = `/api/keyframe?project=${encodeURIComponent(analysis.projectId)}&asset=${encodeURIComponent(analysis.assetId)}&hash=${encodeURIComponent(analysis.sourceHash)}&path=${encodeURIComponent(segment.keyframe.relativePath)}`;
  const body = el('div', 'shot-body');
  const description = segment.description || '语义尚未分析（本地只确认镜头边界与技术质量）';
  body.append(el('p', segment.description ? 'shot-description' : 'shot-description unknown', description));

  const chips = el('div', 'chips');
  chips.append(el('span', 'chip', `景别 ${segment.camera.shotSize}`));
  chips.append(el('span', 'chip', `运动 ${segment.camera.movement}`));
  chips.append(el('span', 'chip', `场景 ${segment.scene.setting}`));
  chips.append(el('span', 'chip', `质量 ${segment.quality?.score ?? '—'}`));
  for (const flag of segment.quality?.flags ?? []) chips.append(el('span', 'chip warn', flag));
  body.append(chips);

  if (segment.scene.environment) addShotLine(body, '环境', segment.scene.environment);
  if (segment.objects.length) {
    addShotLine(body, '对象', segment.objects.map((item) => `${item.label}${item.count !== null ? `×${item.count}` : ''}${item.uncertain ? '（不确定）' : ''}`).join('、'));
  }
  if (segment.actions.length) {
    addShotLine(body, '动作', segment.actions.map((item) => `${item.description}（${formatMs(item.startMs)}–${formatMs(item.endMs)}）`).join('；'));
  }
  const creative = segment.creative || {};
  const opinions = [];
  if (creative.suitableForOpening === true) opinions.push('适合开场');
  if (creative.containsKeyEvent === true) opinions.push('含关键事件');
  if (creative.suitableForEmotion === true) opinions.push('适合情绪');
  if (creative.suitableForTransition === true) opinions.push('适合转场');
  if (opinions.length) addShotLine(body, '创作意见', opinions.join('、'));

  const quality = el('div', 'quality-row');
  quality.append(
    el('span', null, `亮度 ${segment.quality?.brightness ?? '—'}`),
    el('span', null, `对比 ${segment.quality?.contrast ?? '—'}`),
    el('span', null, `锐度 ${segment.quality?.sharpness ?? '—'}`),
  );
  body.append(quality);
  body.append(el('div', 'evidence', `置信度 ${Math.round((segment.confidence || 0) * 100)}% · 证据 ${segment.evidence.join(', ')}`));
  card.append(head, img, body);
  return card;
}

function renderAnalysis(payload) {
  const analysis = payload.analysis;
  byId('empty-state').hidden = Boolean(analysis);
  byId('analysis-view').hidden = !analysis;
  if (!analysis) return;

  const meta = analysis.media;
  byId('asset-title').textContent = meta.fileName || analysis.assetId;
  byId('fact-duration').textContent = formatMs(meta.durationMs);
  byId('fact-resolution').textContent = `${meta.width} × ${meta.height}`;
  byId('fact-fps').textContent = `${meta.frameRate} fps`;
  byId('fact-audio').textContent = meta.hasAudio ? `${meta.audioCodec || '有音轨'}` : '无音轨';

  const status = byId('analysis-status');
  status.textContent = statusLabel(analysis);
  status.className = `status-pill ${statusClass(analysis)}`;
  byId('stale-warning').hidden = payload.stale !== true;
  const jobWarning = byId('job-warning');
  if (payload.job && ['failed', 'cancelled'].includes(payload.job.status)) {
    jobWarning.hidden = false;
    jobWarning.textContent = `最近任务${payload.job.status === 'cancelled' ? '已取消' : '失败'}：${payload.job.errorMessage || payload.job.errorCode || '未知原因'}`;
  } else {
    jobWarning.hidden = true;
  }

  byId('overall-summary').textContent = analysis.overallSummary || (analysis.semanticStatus === 'not_run'
    ? '尚未运行语义模型。级联镜头、关键帧、音频与质量指标均为本地计算。'
    : '模型未返回整体摘要。');
  byId('meta-shots').textContent = String(analysis.sceneSegments.length);
  byId('meta-confidence').textContent = `${Math.round((analysis.confidence || 0) * 100)}%`;
  byId('meta-provider').textContent = analysis.provider.modelId || '本地（未外发）';
  const transfer = analysis.externalTransfer;
  byId('meta-transfer').textContent = transfer.enabled
    ? `${transfer.keyframeIds.length} 张关键帧 / ${formatBytes(transfer.bytes)}`
    : '未发生';
  byId('external-note').textContent = transfer.enabled
    ? `外发目的：${transfer.purpose || '—'}；数据类型：${(transfer.dataTypes || []).join(', ')}；供应商：${analysis.provider.id || '—'}。原始 MP4 未上传。`
    : '外部模型默认关闭；本结果未向第三方发送视频、音频或截图。';

  const shots = byId('shots');
  shots.replaceChildren();
  for (const segment of analysis.sceneSegments) shots.append(renderShot(segment, analysis));
  byId('shot-count').textContent = `${analysis.sceneSegments.length} 个镜头`;

  const audio = analysis.audioSummary;
  if (!audio) {
    byId('audio-summary').textContent = '无音频摘要。';
  } else if (!audio.hasAudio) {
    byId('audio-summary').textContent = '该素材无音轨；本地分析已正常完成。';
  } else {
    byId('audio-summary').textContent = `${audio.codec || '音频'} · ${audio.sampleRate || '—'} Hz · ${audio.channels || '—'} 声道 · 平均 ${audio.meanDbfs ?? '—'} dBFS · 峰值 ${audio.maxDbfs ?? '—'} dBFS · 静音占比 ${Math.round((audio.silenceRatio || 0) * 100)}%。ASR：${audio.asr?.status || 'not_run'}。`;
  }
}

async function loadAnalysis() {
  if (!state.selectedProject || !state.selectedAsset) return;
  setLoadState('读取分析…');
  try {
    const payload = await getJson(`/api/understanding?project=${encodeURIComponent(state.selectedProject)}&asset=${encodeURIComponent(state.selectedAsset)}&verify=1`);
    renderAnalysis(payload);
    setLoadState('');
  } catch (error) {
    if (error.status === 404) {
      byId('empty-state').hidden = false;
      byId('analysis-view').hidden = true;
      byId('empty-state').querySelector('p').textContent = '该素材尚未分析。请运行本地分析命令后刷新。';
      setLoadState('尚未分析');
    } else {
      setLoadState(error.message, true);
    }
  }
}

async function loadAssets() {
  if (!state.selectedProject) return;
  setLoadState('读取素材…');
  try {
    const payload = await getJson(`/api/assets?project=${encodeURIComponent(state.selectedProject)}`);
    state.assets = payload.assets || [];
    fillSelect(byId('asset-select'), state.assets, 'assetId', (row) => `${row.fileName || row.assetId}${row.latest ? ' · 已分析' : ''}`);
    if (state.assets.length > 0) {
      state.selectedAsset = state.assets[0].assetId;
      byId('asset-select').value = state.selectedAsset;
      await loadAnalysis();
    } else {
      state.selectedAsset = null;
      setLoadState('项目没有素材');
    }
  } catch (error) {
    setLoadState(error.message, true);
  }
}

async function loadProjects() {
  setLoadState('读取项目…');
  try {
    const payload = await getJson('/api/projects');
    state.projects = payload.projects || [];
    fillSelect(byId('project-select'), state.projects, 'projectId', (row) => row.title || row.projectId);
    if (state.projects.length > 0) {
      const preferred = state.config?.defaultProjectId && state.projects.some((row) => row.projectId === state.config.defaultProjectId)
        ? state.config.defaultProjectId
        : state.projects[0].projectId;
      state.selectedProject = preferred;
      byId('project-select').value = preferred;
      await loadAssets();
    } else {
      setLoadState('工作区没有项目');
    }
  } catch (error) {
    setLoadState(error.message, true);
  }
}

function bindEvents() {
  byId('project-select').addEventListener('change', async (event) => {
    state.selectedProject = event.target.value;
    byId('empty-state').hidden = false;
    byId('analysis-view').hidden = true;
    await loadAssets();
  });
  byId('asset-select').addEventListener('change', async (event) => {
    state.selectedAsset = event.target.value;
    await loadAnalysis();
  });
  byId('refresh-button').addEventListener('click', () => { void loadProjects(); });
}

async function boot() {
  bindEvents();
  try {
    state.config = await getJson('/api/config');
    const frame = byId('freecut-frame');
    const fallback = byId('editor-fallback');
    frame.addEventListener('load', () => { fallback.hidden = true; });
    frame.addEventListener('error', () => { fallback.hidden = false; });
    byId('freecut-link').href = state.config.freecutUrl;
    frame.src = state.config.freecutUrl;
    setTimeout(() => {
      try {
        if (!frame.contentWindow || frame.contentWindow.location.href === 'about:blank') fallback.hidden = false;
      } catch {
        fallback.hidden = true;
      }
    }, 2500);
    await loadProjects();
  } catch (error) {
    setLoadState(error.message, true);
  }
}

void boot();
