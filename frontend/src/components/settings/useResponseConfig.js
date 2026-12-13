import { useState, useEffect, useCallback } from 'react';
import { apiFetch } from '../../config.js';

const STORAGE_KEY = 'sfa_response_config';

const DEFAULT_CONFIG = {
  detail_level: 'mid',
  max_tokens: 3072,
  effective_detail_tier: 'mid',
  presets: { low: 1024, mid: 3072, high: 8192 },
  limits: { min: 256, max: 16384, forge_floor: 6144 },
  descriptions: {
    low: 'Concise summary & direct answer',
    mid: 'Balanced details, structured tables & key takeaways',
    high: 'In-depth comprehensive breakdown covering all items & nuances',
  },
};

function readCachedConfig() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_CONFIG;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && parsed.max_tokens) {
      return { ...DEFAULT_CONFIG, ...parsed };
    }
  } catch (_) {}
  return DEFAULT_CONFIG;
}

export function useResponseConfig(isAuthenticated) {
  const [responseConfig, setResponseConfig] = useState(readCachedConfig);
  const [isUpdating, setIsUpdating] = useState(false);

  const persistLocal = (next) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch (_) {}
  };

  const refreshResponseConfig = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const serverData = await apiFetch('/api/settings/llm');
      if (serverData && serverData.presets) {
        const cached = readCachedConfig();
        // Keep server presets/limits authoritative; sync saved user selection if changed locally
        const hasLocal = Boolean(localStorage.getItem(STORAGE_KEY));
        if (hasLocal && cached.max_tokens !== serverData.max_tokens) {
          const synced = await apiFetch('/api/settings/llm', {
            method: 'PATCH',
            body: JSON.stringify({
              detail_level: cached.detail_level,
              max_tokens: cached.max_tokens,
            }),
          });
          setResponseConfig(synced);
          persistLocal(synced);
        } else {
          setResponseConfig(serverData);
          persistLocal(serverData);
        }
      }
    } catch (_) {}
  }, [isAuthenticated]);

  useEffect(() => {
    refreshResponseConfig();
  }, [refreshResponseConfig]);

  const updateResponseConfig = useCallback(async ({ detail_level, max_tokens }) => {
    setIsUpdating(true);
    try {
      const updated = await apiFetch('/api/settings/llm', {
        method: 'PATCH',
        body: JSON.stringify({ detail_level, max_tokens }),
      });
      setResponseConfig(updated);
      persistLocal(updated);
      return updated;
    } finally {
      setIsUpdating(false);
    }
  }, []);

  return {
    responseConfig,
    isUpdatingResponseConfig: isUpdating,
    updateResponseConfig,
    refreshResponseConfig,
  };
}
