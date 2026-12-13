import React, { useState, useEffect, useCallback } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';

import { APP_NAME, DEFAULT_MODEL, apiFetch } from './config.js';
import { getStoredUser, authLogout } from './utils/api.js';
import { useConversationManager } from './components/conversation/useConversationManager.js';
import Toast from './components/Toast.jsx';
import Header from './components/Header.jsx';
import LoginPage from './pages/LoginPage.jsx';
import ConversationPage from './pages/ConversationPage.jsx';
import EcosystemToolsPage from './pages/EcosystemToolsPage.jsx';
import ActivityLogsPage from './pages/ActivityLogsPage.jsx';
import ApiSettingsPage from './pages/ApiSettingsPage.jsx';
import CodeModal from './components/CodeModal.jsx';
import ModelModal from './components/ModelModal.jsx';
import ActivityDrawer from './components/ActivityDrawer.jsx';
import { useResponseConfig } from './components/settings/useResponseConfig.js';

const LEGACY_PLACEHOLDERS = new Set(['', 'auto', 'default', 'omniroute', 'omniroute auto']);

const getInitialModel = () => {
  const saved = (localStorage.getItem('sfa_selected_model') || '').trim();
  if (saved && !LEGACY_PLACEHOLDERS.has(saved.toLowerCase())) return saved;
  const envDef = (DEFAULT_MODEL || '').trim();
  return !LEGACY_PLACEHOLDERS.has(envDef.toLowerCase()) ? envDef : '';
};

const App = () => {
  // Auth state — managed via central api.js client (localStorage)
  const [user, setUser] = useState(() => getStoredUser());

  const [modelModalOpen, setModelModalOpen] = useState(false);
  const [logsDrawerOpen, setLogsDrawerOpen] = useState(false);
  const [codeModalData, setCodeModalData] = useState({ isOpen: false, toolName: '', code: '' });
  const [selectedModel, setSelectedModel] = useState(getInitialModel);
  const [availableModels, setAvailableModels] = useState([]);
  const [modelsEndpoint, setModelsEndpoint] = useState('');
  const [modelsMode, setModelsMode] = useState(() => localStorage.getItem('sfa_model_mode') || '');
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsError, setModelsError] = useState(null);
  const [toast, setToast] = useState({ visible: false, title: '', message: '' });

  const lockModelChoice = useCallback((modelId) => {
    const clean = (modelId || '').trim();
    if (!clean) return;
    setSelectedModel(clean);
    try {
      localStorage.setItem('sfa_selected_model', clean);
    } catch (e) {
      console.error('Failed to save selected model:', e);
    }
    apiFetch('/api/settings/model', {
      method: 'POST',
      body: JSON.stringify({ model: clean }),
    }).catch(() => {});
  }, []);

  const loadConnectedModels = useCallback(async (forceRefresh = false) => {
    if (!getStoredUser()) return;
    setModelsLoading(true);
    setModelsError(null);
    try {
      const path = forceRefresh ? '/api/settings/models?refresh=true' : '/api/settings/models';
      const data = await apiFetch(path);
      const liveModels = data.models || [];
      const nextMode = data.mode || 'gateway';
      const prevMode = localStorage.getItem('sfa_model_mode') || '';
      const modeSwitched = Boolean(prevMode && prevMode !== nextMode);

      setAvailableModels(liveModels);
      setModelsEndpoint(data.endpoint || '');
      setModelsMode(nextMode);
      try {
        localStorage.setItem('sfa_model_mode', nextMode);
      } catch (_) {}
      if (data.error) setModelsError(data.error);

      const current = (localStorage.getItem('sfa_selected_model') || '').trim();
      const matched = liveModels.find((m) => m.id === current);
      const isBrokenStored = matched && matched.is_available === false && data.default_model;
      const missingInOllama = nextMode === 'ollama' && !matched;
      const isLegacy = LEGACY_PLACEHOLDERS.has(current.toLowerCase());

      if (!current || isLegacy || isBrokenStored || modeSwitched || missingInOllama) {
        const picked =
          data.default_model ||
          liveModels.find((m) => m.is_available)?.id ||
          liveModels.find((m) => !m.is_combo)?.id ||
          liveModels[0]?.id ||
          '';
        if (picked) lockModelChoice(picked);
      } else {
        apiFetch('/api/settings/model', {
          method: 'POST',
          body: JSON.stringify({ model: current }),
        }).catch(() => {});
      }
    } catch (err) {
      setModelsError(err.message || 'Failed to fetch connected models.');
    } finally {
      setModelsLoading(false);
    }
  }, [lockModelChoice]);

  useEffect(() => {
    if (user) loadConnectedModels();
  }, [user, loadConnectedModels]);

  const showToast = useCallback((title, message) => {
    setToast({ visible: true, title, message });
    setTimeout(() => setToast(prev => ({ ...prev, visible: false })), 3000);
  }, []);

  // Lift conversation & response config to App root so SSE & settings stay synced across routes
  const { responseConfig, updateResponseConfig } = useResponseConfig(Boolean(user));
  const conversationManager = useConversationManager(showToast, selectedModel, Boolean(user), responseConfig);

  const handleLogin = (userData) => {
    setUser(userData);
  };

  const handleLogout = () => {
    setUser(null);
    authLogout().catch((err) => console.error('Logout error:', err));
  };

  const handleInspectCode = (toolName, code) => {
    setCodeModalData({ isOpen: true, toolName, code });
  };

  // Set document title from env & listen for session expiration
  useEffect(() => {
    document.title = APP_NAME;

    const onAuthExpired = () => {
      setUser(null);
      showToast('Session Expired', 'Your session has expired. Please sign in again.');
    };

    window.addEventListener('sfa-auth-expired', onAuthExpired);
    return () => window.removeEventListener('sfa-auth-expired', onAuthExpired);
  }, []);

  // Not logged in → show login page for all routes
  if (!user) {
    return (
      <>
        <LoginPage onLogin={handleLogin} />
        <Toast toast={toast} onClose={() => setToast(prev => ({ ...prev, visible: false }))} />
      </>
    );
  }

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface">
      <Header
        selectedModel={selectedModel}
        onOpenModelModal={() => setModelModalOpen(true)}
        onToggleLogsDrawer={() => setLogsDrawerOpen(!logsDrawerOpen)}
        user={user}
        onLogout={handleLogout}
      />

      <Routes>
        <Route
          path="/"
          element={
            <ConversationPage
              selectedModel={selectedModel}
              conversationManager={conversationManager}
              responseConfig={responseConfig}
              onUpdateResponseConfig={updateResponseConfig}
              onOpenModelModal={() => setModelModalOpen(true)}
              onToggleLogsDrawer={() => setLogsDrawerOpen(!logsDrawerOpen)}
              showToast={showToast}
            />
          }
        />
        <Route
          path="/ecosystem-tools"
          element={<EcosystemToolsPage user={user} onInspectCode={handleInspectCode} showToast={showToast} />}
        />
        <Route
          path="/api-settings"
          element={
            <ApiSettingsPage
              user={user}
              showToast={showToast}
              responseConfig={responseConfig}
              onUpdateResponseConfig={updateResponseConfig}
            />
          }
        />
        <Route
          path="/activity-logs"
          element={<ActivityLogsPage user={user} showToast={showToast} />}
        />
        {/* Catch-all → home */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>

      <ActivityDrawer
        isOpen={logsDrawerOpen}
        onClose={() => setLogsDrawerOpen(false)}
        showToast={showToast}
      />

      <ModelModal
        isOpen={modelModalOpen}
        onClose={() => setModelModalOpen(false)}
        selectedModel={selectedModel}
        availableModels={availableModels}
        modelsEndpoint={modelsEndpoint}
        modelsMode={modelsMode}
        modelsLoading={modelsLoading}
        modelsError={modelsError}
        onRefreshModels={() => loadConnectedModels(true)}
        onSelectModel={(model) => {
          lockModelChoice(model);
          showToast('Model Locked', `Pinned strictly to ${model}`);
        }}
      />

      <CodeModal
        isOpen={codeModalData.isOpen}
        toolName={codeModalData.toolName}
        code={codeModalData.code}
        onClose={() => setCodeModalData(prev => ({ ...prev, isOpen: false, code: '' }))}
        showToast={showToast}
      />

      <Toast toast={toast} onClose={() => setToast(prev => ({ ...prev, visible: false }))} />
    </div>
  );
};

export default App;
