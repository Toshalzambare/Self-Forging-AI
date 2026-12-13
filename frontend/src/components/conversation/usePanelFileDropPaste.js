import { useState, useRef, useEffect, useCallback } from 'react';

function extractPastedFiles(clipboardData) {
  if (!clipboardData) return [];
  const collected = [];
  const seen = new Set();

  const pushUnique = (file) => {
    if (!file) return;
    const key = `${file.name || ''}:${file.size}:${file.type}`;
    if (seen.has(key)) return;
    seen.add(key);

    if (!file.name && file.type) {
      const ext = file.type.split('/')[1]?.split(';')[0] || 'bin';
      const named = new File([file], `pasted-${Date.now()}.${ext}`, { type: file.type });
      collected.push(named);
    } else {
      collected.push(file);
    }
  };

  Array.from(clipboardData.files || []).forEach(pushUnique);
  Array.from(clipboardData.items || []).forEach((item) => {
    if (item.kind === 'file') {
      pushUnique(item.getAsFile());
    }
  });
  return collected;
}

export function usePanelFileDropPaste({ onFilesAdded, disabled = false }) {
  const [isDraggingFiles, setIsDraggingFiles] = useState(false);
  const dragDepthRef = useRef(0);

  const hasFilesTransfer = (e) => Array.from(e.dataTransfer?.types || []).includes('Files');

  const onDragEnter = useCallback((e) => {
    if (disabled || !hasFilesTransfer(e)) return;
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current += 1;
    setIsDraggingFiles(true);
  }, [disabled]);

  const onDragOver = useCallback((e) => {
    if (disabled || !hasFilesTransfer(e)) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
  }, [disabled]);

  const onDragLeave = useCallback((e) => {
    if (disabled || !hasFilesTransfer(e)) return;
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) {
      setIsDraggingFiles(false);
    }
  }, [disabled]);

  const onDrop = useCallback((e) => {
    if (disabled || !hasFilesTransfer(e)) return;
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = 0;
    setIsDraggingFiles(false);
    const files = Array.from(e.dataTransfer?.files || []);
    files.forEach((file) => onFilesAdded?.(file));
  }, [disabled, onFilesAdded]);

  useEffect(() => {
    if (disabled) return undefined;
    const handlePaste = (e) => {
      const files = extractPastedFiles(e.clipboardData);
      if (!files.length) return;
      e.preventDefault();
      files.forEach((file) => onFilesAdded?.(file));
    };
    window.addEventListener('paste', handlePaste);
    return () => window.removeEventListener('paste', handlePaste);
  }, [disabled, onFilesAdded]);

  return {
    isDraggingFiles,
    dragHandlers: { onDragEnter, onDragOver, onDragLeave, onDrop },
  };
}
