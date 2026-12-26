import { useCallback, useEffect, useRef, useState } from 'react';
import { useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import * as Speech from 'expo-speech';
import { isValidPlayableUrl } from '@/utils/format';

export type AudioPlaybackSource = 'audio' | 'speech' | 'simulated';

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
  toggle: () => void;
  stop: () => void;
}

/**
 * Plays Kannada/English audio using expo-audio when a real HTTP/file URL is present.
 * Gracefully falls back to on-device expo-speech (and simulated timer progress if TTS
 * is unavailable on the simulator/device) so playback controls always respond cleanly.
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
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    clearTimer();
    setFallbackPlaying(false);
    setFallbackSeconds(0);
    try {
      if (hasRemoteAudio && status.playing) {
        player.pause();
        void player.seekTo(0);
      }
    } catch {
      // Ignore native audio teardown edge cases on unmount.
    }
    try {
      void Speech.stop();
    } catch {
      // Ignore speech stop errors when TTS module is unavailable.
    }
  }, [clearTimer, hasRemoteAudio, player, status.playing]);

  useEffect(() => {
    if (hasRemoteAudio && status.didJustFinish) {
      void player.seekTo(0);
    }
  }, [hasRemoteAudio, player, status.didJustFinish]);

  useEffect(() => {
    return () => {
      clearTimer();
      try {
        void Speech.stop();
      } catch {
        // Ignore cleanup errors.
      }
    };
  }, [clearTimer]);

  const startFallbackPlayback = useCallback(() => {
    clearTimer();
    setFallbackSeconds(0);
    setFallbackPlaying(true);

    const startTimer = () => {
      timerRef.current = setInterval(() => {
        setFallbackSeconds((prev) => {
          const next = prev + 0.25;
          if (next >= estimatedDurationSeconds) {
            clearTimer();
            setFallbackPlaying(false);
            return 0;
          }
          return next;
        });
      }, 250);
    };

    const trimmed = speechText.trim();
    if (trimmed.length === 0) {
      setFallbackSource('simulated');
      startTimer();
      return;
    }

    try {
      setFallbackSource('speech');
      Speech.speak(trimmed, {
        language: speechLanguage,
        rate: 0.95,
        onDone: () => {
          clearTimer();
          setFallbackPlaying(false);
          setFallbackSeconds(0);
        },
        onStopped: () => {
          clearTimer();
          setFallbackPlaying(false);
        },
        onError: () => {
          setFallbackSource('simulated');
        },
      });
      startTimer();
    } catch {
      setFallbackSource('simulated');
      startTimer();
    }
  }, [clearTimer, estimatedDurationSeconds, speechLanguage, speechText]);

  const toggle = useCallback(() => {
    if (hasRemoteAudio && status.isLoaded) {
      if (status.playing) {
        player.pause();
      } else {
        player.play();
      }
      return;
    }

    if (fallbackPlaying) {
      stop();
    } else {
      startFallbackPlayback();
    }
  }, [
    fallbackPlaying,
    hasRemoteAudio,
    player,
    startFallbackPlayback,
    status.isLoaded,
    status.playing,
    stop,
  ]);

  if (hasRemoteAudio && status.isLoaded) {
    const duration = status.duration > 0 ? status.duration : estimatedDurationSeconds;
    const current = Math.max(0, status.currentTime);
    return {
      isPlaying: status.playing,
      progress: duration > 0 ? Math.min(1, current / duration) : 0,
      durationSeconds: duration,
      currentSeconds: current,
      source: 'audio',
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
    toggle,
    stop,
  };
}
