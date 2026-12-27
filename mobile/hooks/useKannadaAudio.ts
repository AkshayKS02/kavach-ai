import { useCallback, useEffect, useRef, useState } from 'react';
import { useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import * as Speech from 'expo-speech';
import { isValidPlayableUrl } from '@/utils/format';

export type AudioPlaybackSource = 'audio' | 'speech' | 'simulated';

export interface AudioToggleState {
  canPlayRemote: boolean;
  remotePlaying: boolean;
  fallbackPlaying: boolean;
  speechActive: boolean;
}

export type AudioTogglePlan =
  | {
      action: 'pause_remote' | 'play_remote';
      stopFallbackFirst: boolean;
    }
  | {
      action: 'stop_fallback' | 'start_fallback';
    };

/**
 * Resolves the next toggle action so speech fallback is always stopped before
 * remote audio playback begins, preventing overlapping audio streams.
 */
export function resolveAudioTogglePlan(state: AudioToggleState): AudioTogglePlan {
  if (state.canPlayRemote) {
    return {
      action: state.remotePlaying ? 'pause_remote' : 'play_remote',
      stopFallbackFirst: state.fallbackPlaying || state.speechActive,
    };
  }
  return {
    action: state.fallbackPlaying ? 'stop_fallback' : 'start_fallback',
  };
}

interface UseKannadaAudioOptions {
  audioUrl: string | null;
  speechText: string;
  speechLanguage: 'kn-IN' | 'en-IN';
  estimatedDurationSeconds?: number;
}

interface UseKannadaAudioResult {
  isPlaying: boolean;
  progress: number;
  durationSeconds: number;
  currentSeconds: number;
  source: AudioPlaybackSource;
  didFallbackFromUrl: boolean;
  toggle: () => void;
  stop: () => void;
}

/**
 * Plays Kannada/English audio using expo-audio when a real HTTP/file URL is present.
 * Gracefully falls back to on-device expo-speech (and simulated timer progress if TTS
 * is unavailable on the simulator/device) whenever the URL is missing, fails to load,
 * or reports a playback error.
 *
 * Lifecycle guarantees:
 * - While Speech.speak() is active, the progress timer never flips isPlaying=false early.
 * - Stale Speech callbacks after stop/restart/unmount are ignored via playback tokens.
 * - Remote expo-audio player is paused on unmount and reset cleanly on finish.
 */
export function useKannadaAudio({
  audioUrl,
  speechText,
  speechLanguage,
  estimatedDurationSeconds = 30,
}: UseKannadaAudioOptions): UseKannadaAudioResult {
  const hasRemoteAudio = isValidPlayableUrl(audioUrl);
  const player = useAudioPlayer(hasRemoteAudio ? { uri: audioUrl } : null, {
    updateInterval: 250,
  });
  const status = useAudioPlayerStatus(player);

  const [fallbackPlaying, setFallbackPlaying] = useState(false);
  const [fallbackSeconds, setFallbackSeconds] = useState(0);
  const [fallbackSource, setFallbackSource] = useState<AudioPlaybackSource>('speech');
  const [remoteFailed, setRemoteFailed] = useState(false);

  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const isMountedRef = useRef(true);
  const playbackTokenRef = useRef(0);
  const speechActiveRef = useRef(false);
  const playerRef = useRef(player);
  const hasRemoteAudioRef = useRef(hasRemoteAudio);

  useEffect(() => {
    playerRef.current = player;
  }, [player]);

  useEffect(() => {
    hasRemoteAudioRef.current = hasRemoteAudio;
  }, [hasRemoteAudio]);

  // Reset remote failure state whenever the target audio URL changes.
  useEffect(() => {
    setRemoteFailed(false);
  }, [audioUrl]);

  // Detect native expo-audio playback errors (e.g., expired signed URL, unreachable host).
  useEffect(() => {
    if (hasRemoteAudio && status.error) {
      setRemoteFailed(true);
    }
  }, [hasRemoteAudio, status.error]);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const stopFallback = useCallback(() => {
    playbackTokenRef.current += 1;
    speechActiveRef.current = false;
    clearTimer();

    if (isMountedRef.current) {
      setFallbackPlaying(false);
      setFallbackSeconds(0);
    }

    try {
      void Promise.resolve(Speech.stop()).catch(() => {});
    } catch {
      // Ignore speech stop errors when TTS module is unavailable.
    }
  }, [clearTimer]);

  const stop = useCallback(() => {
    stopFallback();

    try {
      if (hasRemoteAudioRef.current) {
        playerRef.current.pause();
        void playerRef.current.seekTo(0).catch(() => {});
      }
    } catch {
      // Ignore native audio teardown edge cases on unmount.
    }
  }, [stopFallback]);

  // Prevent simultaneous speech/simulated fallback and remote audio on async state transitions.
  useEffect(() => {
    if (hasRemoteAudio && status.playing && (fallbackPlaying || speechActiveRef.current)) {
      stopFallback();
    }
  }, [fallbackPlaying, hasRemoteAudio, status.playing, stopFallback]);

  useEffect(() => {
    if (hasRemoteAudio && status.didJustFinish) {
      try {
        player.pause();
      } catch {
        // Ignore pause race on finish.
      }
      void player.seekTo(0).catch(() => {});
    }
  }, [hasRemoteAudio, player, status.didJustFinish]);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      playbackTokenRef.current += 1;
      speechActiveRef.current = false;
      clearTimer();
      try {
        if (hasRemoteAudioRef.current) {
          playerRef.current.pause();
        }
      } catch {
        // Ignore player teardown errors on unmount.
      }
      try {
        void Speech.stop();
      } catch {
        // Ignore cleanup errors.
      }
    };
  }, [clearTimer]);

  const startFallbackPlayback = useCallback(() => {
    playbackTokenRef.current += 1;
    const token = playbackTokenRef.current;
    clearTimer();
    speechActiveRef.current = false;

    if (isMountedRef.current) {
      setFallbackSeconds(0);
      setFallbackPlaying(true);
    }

    const startTimer = () => {
      timerRef.current = setInterval(() => {
        if (!isMountedRef.current || playbackTokenRef.current !== token) {
          clearTimer();
          return;
        }
        setFallbackSeconds((prev) => {
          const next = prev + 0.25;
          if (speechActiveRef.current) {
            // Do not flip isPlaying=false while Speech.speak() is still speaking.
            return Math.min(next, Math.max(0, estimatedDurationSeconds - 0.25));
          }
          if (next >= estimatedDurationSeconds) {
            clearTimer();
            if (isMountedRef.current && playbackTokenRef.current === token) {
              setFallbackPlaying(false);
            }
            return 0;
          }
          return next;
        });
      }, 250);
    };

    const trimmed = speechText.trim();
    if (trimmed.length === 0) {
      if (isMountedRef.current) {
        setFallbackSource('simulated');
      }
      startTimer();
      return;
    }

    try {
      speechActiveRef.current = true;
      if (isMountedRef.current) {
        setFallbackSource('speech');
      }
      Speech.speak(trimmed, {
        language: speechLanguage,
        rate: 0.95,
        onDone: () => {
          if (playbackTokenRef.current !== token) return;
          speechActiveRef.current = false;
          clearTimer();
          if (isMountedRef.current) {
            setFallbackPlaying(false);
            setFallbackSeconds(0);
          }
        },
        onStopped: () => {
          if (playbackTokenRef.current !== token) return;
          speechActiveRef.current = false;
          clearTimer();
          if (isMountedRef.current) {
            setFallbackPlaying(false);
          }
        },
        onError: () => {
          if (playbackTokenRef.current !== token) return;
          speechActiveRef.current = false;
          if (isMountedRef.current) {
            setFallbackSource('simulated');
          }
        },
      });
      startTimer();
    } catch {
      speechActiveRef.current = false;
      if (isMountedRef.current) {
        setFallbackSource('simulated');
      }
      startTimer();
    }
  }, [clearTimer, estimatedDurationSeconds, speechLanguage, speechText]);

  const canPlayRemote = hasRemoteAudio && status.isLoaded && !remoteFailed && !status.error;

  const toggle = useCallback(() => {
    const plan = resolveAudioTogglePlan({
      canPlayRemote,
      remotePlaying: status.playing,
      fallbackPlaying,
      speechActive: speechActiveRef.current,
    });

    if (plan.action === 'pause_remote') {
      if (plan.stopFallbackFirst) {
        stopFallback();
      }
      try {
        player.pause();
        return;
      } catch {
        setRemoteFailed(true);
      }
    } else if (plan.action === 'play_remote') {
      // Stop speech fallback and invalidate pending callbacks before starting remote audio.
      if (plan.stopFallbackFirst) {
        stopFallback();
      }
      try {
        player.play();
        return;
      } catch {
        setRemoteFailed(true);
      }
    }

    if (plan.action === 'stop_fallback') {
      stop();
    } else {
      startFallbackPlayback();
    }
  }, [
    canPlayRemote,
    fallbackPlaying,
    player,
    startFallbackPlayback,
    status.playing,
    stop,
    stopFallback,
  ]);

  if (canPlayRemote) {
    const duration = status.duration > 0 ? status.duration : estimatedDurationSeconds;
    const current = Math.max(0, status.currentTime);
    return {
      isPlaying: status.playing,
      progress: duration > 0 ? Math.min(1, current / duration) : 0,
      durationSeconds: duration,
      currentSeconds: current,
      source: 'audio',
      didFallbackFromUrl: false,
      toggle,
      stop,
    };
  }

  return {
    isPlaying: fallbackPlaying,
    progress:
      estimatedDurationSeconds > 0
        ? Math.min(1, fallbackSeconds / estimatedDurationSeconds)
        : 0,
    durationSeconds: estimatedDurationSeconds,
    currentSeconds: fallbackSeconds,
    source: fallbackSource,
    didFallbackFromUrl: hasRemoteAudio && remoteFailed,
    toggle,
    stop,
  };
}
