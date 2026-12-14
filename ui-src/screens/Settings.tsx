import {useCallback, useEffect, useMemo, useRef, useState} from 'react';

import {KineticTitle} from '../components/KineticTitle';
import {api} from '../lib/api';
import type {KeyOverlayState} from '../lib/types';
import {formatLengthLong} from '../lib/format';
import {availableLocales, currentLocale, setLocale, t, tNode} from '../lib/i18n';
import {inputGroupFix} from '../lib/inputGroup';
import {LOCALE_LABELS, type LocaleName} from '../locales';
import {
  EFFECTS_MODES,
  applyEffects,
  effectsNote,
  isEffectsMode,
  subscribeEffects,
  type EffectsMode,
} from '../lib/effects';
import {
  RESOLUTION_PRESETS,
  SOUND_FIELDS,
  bufferNote,
  draftFromConfig,
  newClipPreset,
  patchFromDraft,
  renderClipName,
  requiredBuffer,
  resolvedResolution,
  type ClipPreset,
  type Draft,
} from '../lib/settingsDraft';
import {ACCENTS, ACCENT_NAMES} from '../theme/accents';
import {useStore} from '../state/store';
import {Modal} from '../components/Modal';
import {IconCheck, IconClose, IconPlus} from '../components/Icons';
import {AccentPicker} from '../components/AccentPicker';
import {useAccentChoice} from '../lib/accentChoice';
import {customAccent as deriveCustom} from '../theme/viceTheme';
import {AudioTracks, type AudioSource} from '../components/settings/AudioTracks';
import {KeyPicker} from '../components/settings/KeyPicker';
import {SoundPackPicker} from '../components/settings/SoundPackPicker';
import {KeyCapture} from '../components/settings/KeyCapture';
import {
  Row,
  Select,
  Slider,
  SoundGrid,
  TextArea,
  TextField,
  Toggle,
  type RowNote,
} from '../components/settings/Fields';

const SECTIONS = [
  ['recording', 'settings.secRecording'],
  ['audio', 'settings.secAudio'],
  ['hotkeys', 'settings.secHotkeys'],
  ['storage', 'settings.secStorage'],
  ['sharing', 'settings.secSharing'],
  ['discord', 'settings.secDiscord'],
  ['overlay', 'settings.secOverlay'],
  ['appearance', 'settings.secAppearance'],
] as const;

type SectionId = (typeof SECTIONS)[number][0];

interface DisplayInfo {
  displays: Array<{id: string; label?: string}>;
  warning?: string | null;
  follow_mouse_supported?: boolean;
}

export function Settings() {
  const {state, hotkey, saveConfig, notify} = useStore();
  const {choose, chooseCustom, chooseMatugen, seed} = useAccentChoice();
  const matugenColors = state.matugen;
  const [picking, setPicking] = useState(false);
  const customBase = seed ? deriveCustom(seed).ramp.base : null;
  const {config, accent, status} = state;

  const [draft, setDraft] = useState<Draft | null>(null);
  const [baseline, setBaseline] = useState<string>('');
  const [displays, setDisplays] = useState<DisplayInfo>({displays: [], warning: null});
  const [sources, setSources] = useState<{sources: AudioSource[]; warning?: string | null}>({
    sources: [],
  });
  const [trackPick, setTrackPick] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [section, setSection] = useState<SectionId>('recording');
  const [restartNeeded, setRestartNeeded] = useState(false);
  const [wfMicPrompt, setWfMicPrompt] = useState(false);
  const [effects, setEffects] = useState<EffectsMode>('auto');
  const [, forceEffectsNote] = useState(0);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  const bodyRef = useRef<HTMLDivElement>(null);
  const update = useCallback(
    (patch: Partial<Draft>) => setDraft((prev) => (prev ? {...prev, ...patch} : prev)),
    [],
  );

  // The draft is seeded once. Later config merges (a mic toggle from Home, for
  // instance) must not wipe edits in progress, so the reseed is keyed on the
  // config arriving rather than on it changing.
  useEffect(() => {
    if (!config || draft) return;
    const next = draftFromConfig(config);
    setDraft(next);
    setBaseline(JSON.stringify(patchFromDraft(next)));
  }, [config, draft]);

  useEffect(() => {
    void api
      .getAppState()
      .then((s) => {
        const mode = isEffectsMode(s.effects_mode) ? s.effects_mode : 'auto';
        setEffects(mode);
        applyEffects(mode);
      })
      .catch(() => applyEffects('auto'));
    return subscribeEffects(() => forceEffectsNote((n) => n + 1));
  }, []);

  const loadDisplays = useCallback(async (backend: string) => {
    try {
      const info = await api.displays(backend || 'auto');
      setDisplays(info as unknown as DisplayInfo);
    } catch {
      setDisplays({displays: [], warning: t('settings.displayLoadFailed')});
    }
  }, []);

  const loadSources = useCallback(async () => {
    try {
      const info = await api.audioSources();
      setSources(info as unknown as {sources: AudioSource[]; warning?: string | null});
      setTrackPick((prev) => prev || (info.sources as AudioSource[])[0]?.id || '');
    } catch {
      setSources({
        sources: [{id: 'default_output', label: t('settings.defaultOutput')}],
        warning: t('settings.sourceLoadFailed'),
      });
    }
  }, []);

  useEffect(() => {
    if (!draft) return;
    void loadDisplays(draft.backend);
    // Only the backend changes what is enumerable, so this does not rerun on
    // every keystroke elsewhere in the form.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft?.backend, loadDisplays]);

  useEffect(() => {
    void loadSources();
  }, [loadSources]);

  const goTo = (id: SectionId) => {
    setSection(id);
    bodyRef.current?.scrollTo({top: 0, behavior: 'instant'});
  };

  const dirty = useMemo(
    () => (draft ? JSON.stringify(patchFromDraft(draft)) !== baseline : false),
    [draft, baseline],
  );

  // Leaving with unsaved changes is the one way this screen can lose work.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  if (!draft) {
    return (
      <div className="settings">
        <p className="home-empty">{t('settings.loading')}</p>
      </div>
    );
  }

  const fail = (title: string, err: unknown) =>
    notify({
      kind: 'error',
      title,
      detail: (err as Error)?.message,
      tone: 'error',
      holdMs: 7000,
    });

  const say = (title: string, detail?: string) =>
    notify({kind: 'info', title, detail, tone: 'accent', holdMs: 3500});

  /** Persist one field on the spot, for the controls Home also owns. */
  const persistNow = async (
    patch: Record<string, Record<string, unknown>>,
    onOk: () => void,
    failure: string,
  ) => {
    try {
      const result = await saveConfig(patch);
      if (result.applied === false && result.warning) {
        notify({
          kind: 'error',
          title: t('settings.savedNotApplied'),
          detail: result.warning,
          tone: 'error',
          holdMs: 8000,
        });
      } else {
        onOk();
      }
      // The baseline moves with it, or the save bar would report a change the
      // daemon already has.
      setBaseline((prev) => {
        const merged = {...JSON.parse(prev)} as Record<string, Record<string, unknown>>;
        for (const [group, values] of Object.entries(patch)) {
          merged[group] = {...(merged[group] ?? {}), ...values};
        }
        return JSON.stringify(merged);
      });
    } catch (err) {
      fail(failure, err);
    }
  };

  const micNeedsWfChoice =
    !draft.captureMic &&
    draft.captureAudio &&
    draft.wfMicStrategy === 'prompt' &&
    (draft.backend === 'wf-recorder' || status.backend === 'wf-recorder');

  const setMic = async (enabled: boolean, strategy?: string) => {
    update({captureMic: enabled, ...(strategy ? {wfMicStrategy: strategy} : {})});
    await persistNow(
      {recording: {capture_microphone: enabled, ...(strategy ? {wf_microphone_strategy: strategy} : {})}},
      () =>
        say(
          enabled ? t('settings.micOn') : t('settings.micOff'),
          enabled ? t('settings.micOnDetail') : t('settings.micOffDetail'),
        ),
      t('settings.errMic'),
    );
  };

  const save = async () => {
    if (resolvedResolution(draft) === false) {
      notify({
        kind: 'error',
        title: t('settings.badResolutionTitle'),
        detail: t('settings.badResolutionDetail'),
        tone: 'error',
        holdMs: 6000,
      });
      goTo('recording');
      return;
    }

    // The buffer cannot be shorter than the longest clip a key can save. Show
    // the correction rather than performing it behind the user's back.
    const buffer = requiredBuffer(draft);
    const corrected = buffer !== draft.bufferDuration;
    if (corrected) update({bufferDuration: buffer});

    const patch = patchFromDraft({...draft, bufferDuration: buffer});
    const sharingChanged =
      Number(patch.sharing.port) !== Number(config?.sharing?.port ?? 8765) ||
      Boolean(patch.sharing.cloudflare_tunnel) !== Boolean(config?.sharing?.cloudflare_tunnel !== false);

    setSaving(true);
    try {
      const result = await saveConfig(patch);
      if (result.applied === false && result.warning) {
        notify({
          kind: 'error',
          title: t('settings.savedNotApplied'),
          detail: result.warning,
          tone: 'error',
          holdMs: 9000,
        });
      } else {
        say(
          t('settings.saved'),
          corrected ? t('settings.bufferRaised', {length: formatLengthLong(buffer)}) : undefined,
        );
      }
      if (result.restart_required && sharingChanged) setRestartNeeded(true);
      setBaseline(JSON.stringify(patch));
    } catch (err) {
      fail(t('settings.errSave'), err);
    } finally {
      setSaving(false);
    }
  };

  const revert = () => {
    if (!config) return;
    const next = draftFromConfig(config);
    setDraft(next);
    setBaseline(JSON.stringify(patchFromDraft(next)));
  };

  const setEffectsMode = (mode: EffectsMode) => {
    setEffects(mode);
    applyEffects(mode);
    void api
      .setAppState({effects_mode: mode})
      .catch((err) => console.debug('Saving the effects mode failed', err));
  };

  const buffer = bufferNote(draft);
  const followSupported = displays.follow_mouse_supported !== false;
  // Window pinning is GSR-only; status.backend is what's actually running,
  // not just configured (backend can be "auto").
  const windowCaptureBackend = draft.backend === 'gsr' || status.backend === 'gpu-screen-recorder';
  const windowCaptureSupported = windowCaptureBackend && !status.window_capture_unavailable;

  return (
    <div className="settings">
      <header className="settings-head">
        <KineticTitle title={t('settings.title')} />
      </header>

      <nav className="settings-rail" aria-label={t('settings.sections')}>
        {SECTIONS.map(([id, labelKey]) => (
          <button
            key={id}
            type="button"
            className="rail-chip"
            aria-controls={`settings-${id}`}
            aria-current={section === id ? 'true' : undefined}
            onClick={() => goTo(id)}
          >
            <SectionGlyph name={id} />
            <span>{t(labelKey)}</span>
          </button>
        ))}
      </nav>

      <div className="settings-body" ref={bodyRef}>
        <Card id="recording" title={t('settings.secRecording')} active={section === 'recording'}>
          <p className="pref-explain">{t('preferences.summary')}</p>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.history')}</h3>
              <Row help={t('preferences.clipTip', {key: hotkey})} label={t('settings.clipDuration')}>
                <Slider
                  label={t('settings.clipDuration')}
                  exact
                  value={draft.clipDuration}
                  min={5}
                  max={1800}
                  step={5}
                  onChange={(clipDuration) => update({clipDuration})}
                  format={formatLengthLong}
                />
              </Row>
              <Row
                label={t('settings.bufferDuration')}
                note={buffer.tone === 'warning' ? buffer : {text: t('preferences.bufferTip')}}
              >
                <Slider
                  label={t('settings.bufferDuration')}
                  exact
                  value={draft.bufferDuration}
                  min={30}
                  max={1800}
                  step={30}
                  onChange={(bufferDuration) => update({bufferDuration})}
                  format={formatLengthLong}
                />
              </Row>
            </div>
            <div className="pref-group">
              <h3>{t('preferences.target')}</h3>
              <Row
                label={t('settings.display')}
                note={displayNote(draft, displays).tone === 'warning' ? displayNote(draft, displays) : null}
              >
                <Select
                  label={t('settings.display')}
                  value={draft.display}
                  disabled={(draft.followMouse && followSupported) || draft.windowCapture}
                  onChange={(display) => update({display})}
                  options={displayOptions(draft, displays)}
                />
              </Row>
              <Row
                help={t('preferences.captureTip')}
                label={t('settings.windowCapture')}
                note={
                  windowCaptureSupported
                    ? null
                    : {
                        text: windowCaptureBackend
                          ? t('settings.windowCaptureNeedsX11')
                          : t('settings.windowCaptureUnsupported'),
                        tone: 'warning' as const,
                      }
                }
              >
                <Toggle
                  label={t('settings.windowCapture')}
                  checked={windowCaptureSupported && draft.windowCapture}
                  disabled={!windowCaptureSupported}
                  onChange={(windowCapture) =>
                    update({windowCapture, followMouse: windowCapture ? false : draft.followMouse})
                  }
                />
              </Row>
              <Row
                help={t('preferences.mouseTip')}
                label={t('settings.followMouse')}
                note={
                  followSupported
                    ? null
                    : {
                        text: t('settings.followMouseUnsupported'),
                        tone: 'warning' as const,
                      }
                }
              >
                <Toggle
                  label={t('settings.followMouse')}
                  checked={followSupported && draft.followMouse}
                  disabled={!followSupported || draft.windowCapture}
                  onChange={(followMouse) => update({followMouse})}
                />
              </Row>
            </div>
          </div>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.video')}</h3>
              <Row label={t('settings.resolution')}>
                <Select
                  label={t('settings.resolution')}
                  value={draft.resolution}
                  onChange={(resolution) => update({resolution})}
                  options={[
                    ...resolutionOptions(),
                    ['custom', t('settings.resolutionCustom')] as [string, string],
                  ]}
                />
              </Row>
              {draft.resolution === 'custom' ? (
                <Row
                  label={t('settings.customResolution')}
                  note={
                    resolvedResolution(draft) === false
                      ? {text: t('settings.customResolutionWarn'), tone: 'warning' as const}
                      : null
                  }
                  help={t('settings.customResolutionHelp')}
                >
                  <TextField
                    label={t('settings.customResolution')}
                    mono
                    value={draft.customResolution}
                    placeholder="1600x900"
                    onChange={(customResolution) => update({customResolution})}
                  />
                </Row>
              ) : null}
              <Row label={t('settings.frameRate')}>
                <Select
                  label={t('settings.frameRate')}
                  value={draft.fps}
                  onChange={(fps) => update({fps})}
                  options={['24', '30', '50', '60', '120', '144'].map(
                    (v) => [v, t('settings.fpsOption', {fps: v})] as [string, string],
                  )}
                />
              </Row>
            </div>
            <Fold
              title={t('preferences.encoder')}
              value={[
                draft.container.toUpperCase(),
                draft.encoder === 'auto' ? t('preferences.automatic') : draft.encoder,
                draft.colorDepth + ' ' + t('preferences.bits'),
              ].join(' · ')}
            >
              <Row label={t('settings.container')} help={t('settings.containerHelp')}>
                <Select
                  label={t('settings.container')}
                  value={draft.container}
                  onChange={(container) => update({container})}
                  options={[
                    ['mp4', t('settings.containerMp4')],
                    ['mkv', t('settings.containerMkv')],
                  ]}
                />
              </Row>
              <Row label={t('settings.encoder')} help={t('settings.encoderHelp')}>
                <Select
                  label={t('settings.encoder')}
                  value={draft.encoder}
                  onChange={(encoder) => update({encoder})}
                  options={[
                    ['auto', t('settings.optAutoRecommended')],
                    ['h264_nvenc', t('settings.encoderH264Nvenc')],
                    ['hevc_nvenc', t('settings.encoderHevcNvenc')],
                    ['h264_vaapi', t('settings.encoderH264Vaapi')],
                    ['hevc_vaapi', t('settings.encoderHevcVaapi')],
                    ['av1_nvenc', t('settings.encoderAv1Nvenc')],
                    ['av1_vaapi', t('settings.encoderAv1Vaapi')],
                    ['h264_vulkan', t('settings.encoderH264Vulkan')],
                    ['hevc_vulkan', t('settings.encoderHevcVulkan')],
                    ['av1_vulkan', t('settings.encoderAv1Vulkan')],
                    ['libx264', t('settings.encoderX264')],
                    ['libx265', t('settings.encoderX265')],
                  ]}
                />
              </Row>
              <Row label={t('settings.colourDepth')} help={t('settings.colourDepthHelp')}>
                <Select
                  label={t('settings.colourDepth')}
                  value={draft.colorDepth}
                  onChange={(colorDepth) => update({colorDepth})}
                  options={[
                    ['8', t('settings.colour8')],
                    ['10', t('settings.colour10')],
                  ]}
                />
              </Row>
            </Fold>
            <Fold
              title={t('preferences.engine')}
              value={
                draft.backend !== 'auto' ||
                draft.gsrSource !== 'auto' ||
                draft.gsrArgs ||
                draft.replayStorage !== 'auto'
                  ? t('preferences.saved')
                  : t('preferences.standard')
              }
            >
              <Row label={t('settings.replayStorage')} help={t('settings.replayStorageHelp')}>
                <Select
                  label={t('settings.replayStorage')}
                  value={draft.replayStorage}
                  onChange={(replayStorage) => update({replayStorage})}
                  options={[
                    ['auto', t('settings.optAutoRecommended')],
                    ['ram', t('settings.replayRam')],
                    ['disk', t('settings.replayDisk')],
                  ]}
                />
              </Row>
              <Row label={t('settings.backend')} help={t('settings.backendHelp')}>
                <Select
                  label={t('settings.backend')}
                  value={draft.backend}
                  onChange={(backend) => update({backend})}
                  options={[
                    ['auto', t('settings.optAutoRecommended')],
                    ['gsr', 'gpu-screen-recorder'],
                    ['wf-recorder', t('settings.backendWf')],
                    ['ffmpeg', t('settings.backendFfmpeg')],
                  ]}
                />
              </Row>
              {status.gsr?.flatpak || draft.gsrSource !== 'auto' ? (
                <Row label={t('settings.gsrSource')} help={t('settings.gsrSourceHelp')}>
                  <Select
                    label={t('settings.gsrSource')}
                    value={draft.gsrSource}
                    onChange={(gsrSource) => update({gsrSource})}
                    options={[
                      ['auto', t('settings.gsrSourceAuto')],
                      ['native', t('settings.gsrSourceNative')],
                      ['flatpak', t('settings.gsrSourceFlatpak')],
                    ]}
                  />
                </Row>
              ) : null}
              <Row label={t('settings.gsrArgs')} stack>
                <TextField
                  label={t('settings.gsrArgs')}
                  wide
                  mono
                  value={draft.gsrArgs}
                  placeholder="-k hevc -bm cbr -q 20000 -fm cfr"
                  onChange={(gsrArgs) => update({gsrArgs})}
                />
              </Row>
            </Fold>
          </div>
        </Card>
        <Card id="audio" title={t('settings.secAudio')} active={section === 'audio'}>
          <p className="pref-explain">{t('preferences.audioNote')}</p>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.desktop')}</h3>
              <Row label={t('settings.captureDesktopAudio')}>
                <Toggle
                  label={t('settings.captureDesktopAudio')}
                  checked={draft.captureAudio}
                  onChange={(captureAudio) => update({captureAudio})}
                />
              </Row>
              <Row label={t('settings.desktopSource')} note={desktopSourceNote(draft, sources)}>
                <Select
                  label={t('settings.desktopSource')}
                  value={draft.desktopSource}
                  onChange={(desktopSource) => update({desktopSource})}
                  options={groupedSourceOptions(draft.desktopSource, sources.sources)}
                />
              </Row>
              {draft.audioTracks.length === 0 ? (
                <Row label={t('settings.desktopVolume')}>
                  <Slider
                    label={t('settings.desktopVolume')}
                    value={draft.desktopVolume}
                    min={0}
                    max={200}
                    step={5}
                    onChange={(desktopVolume) => update({desktopVolume})}
                    format={(v) => `${v}%`}
                  />
                </Row>
              ) : null}
            </div>
          </div>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.mic')}</h3>
              <Row immediate label={t('settings.captureMic')}>
                <Toggle
                  label={t('settings.captureMic')}
                  checked={draft.captureMic}
                  onChange={(next) => {
                    if (next && micNeedsWfChoice) setWfMicPrompt(true);
                    else void setMic(next);
                  }}
                />
              </Row>
              <Row label={t('settings.micSource')}>
                <Select
                  label={t('settings.micSource')}
                  value={draft.micSource}
                  onChange={(micSource) => update({micSource})}
                  options={micSourceOptions(draft.micSource, sources.sources)}
                />
              </Row>
              {draft.audioTracks.length === 0 ? (
                <Row label={t('settings.micVolume')}>
                  <Slider
                    label={t('settings.micVolume')}
                    value={draft.micVolume}
                    min={0}
                    max={200}
                    step={5}
                    onChange={(micVolume) => update({micVolume})}
                    format={(v) => `${v}%`}
                  />
                </Row>
              ) : null}{' '}
              <Row help={t('preferences.monoTip')} label={t('settings.micMono')}>
                <Toggle
                  label={t('settings.micMono')}
                  checked={draft.micMono}
                  onChange={(micMono) => update({micMono})}
                />
              </Row>
            </div>
            <Fold
              title={t('preferences.compat')}
              value={draft.wfMicStrategy !== 'prompt' ? t('preferences.saved') : t('preferences.standard')}
            >
              <Row label={t('settings.wfMicMode')} help={t('settings.wfMicModeHelp')}>
                <Select
                  label={t('settings.wfMicMode')}
                  value={draft.wfMicStrategy}
                  onChange={(wfMicStrategy) => update({wfMicStrategy})}
                  options={[
                    ['prompt', t('settings.wfMicPrompt')],
                    ['backend_fallback', t('settings.wfMicFallback')],
                    ['mic_only', t('settings.wfMicOnly')],
                  ]}
                />
              </Row>
            </Fold>
            <Fold
              title={t('preferences.tracks')}
              value={t('preferences.trackCount', {count: draft.audioTracks.length})}
              open={draft.audioTracks.length > 0}
            >
              <Row label={t('settings.audioTracks')} stack help={t('settings.audioTracksHelp')}>
                <AudioTracks
                  tracks={draft.audioTracks}
                  sources={sources.sources}
                  mixFirst={draft.mixFirstTrack}
                  desktopAudioOn={draft.captureAudio}
                  pick={trackPick}
                  onPickChange={setTrackPick}
                  onChange={(audioTracks) => update({audioTracks})}
                  volumes={draft.audioTrackVolumes}
                  onVolumeChange={(id, percent) =>
                    update({audioTrackVolumes: {...draft.audioTrackVolumes, [id]: percent}})
                  }
                  micTrack={
                    draft.captureMic &&
                    !draft.audioTracks.some((track) =>
                      track.split('|').includes(draft.micSource || 'default_input'),
                    )
                      ? {value: draft.micVolume, onChange: (micVolume) => update({micVolume})}
                      : null
                  }
                  refreshing={refreshing}
                  onDuplicate={() =>
                    notify({
                      kind: 'error',
                      title: t('settings.duplicateTrack'),
                      tone: 'error',
                      holdMs: 3500,
                    })
                  }
                  onRefresh={() => {
                    setRefreshing(true);
                    void loadSources()
                      .then(() => say(t('settings.sourcesRefreshed')))
                      .finally(() => setRefreshing(false));
                  }}
                />
              </Row>
              <Row label={t('settings.mixFirstTrack')} help={t('settings.mixFirstTrackHelp')}>
                <Toggle
                  label={t('settings.mixFirstTrack')}
                  checked={draft.mixFirstTrack}
                  onChange={(mixFirstTrack) => update({mixFirstTrack})}
                />
              </Row>
            </Fold>
            <div className="pref-group">
              <h3>{t('preferences.notifications')}</h3>
              <Row label={t('settings.notifyVolume')}>
                <Slider
                  label={t('settings.notifyVolume')}
                  value={draft.notifyVolume}
                  min={0}
                  max={100}
                  step={5}
                  onChange={(notifyVolume) => update({notifyVolume})}
                  format={(v) => (v > 0 ? `${v}%` : t('settings.volumeOff'))}
                />
              </Row>
              <Row label={t('sounds.label')}>
                <SoundPackPicker value={draft.soundPack} onChange={(soundPack) => update({soundPack})} />
              </Row>
            </div>
            <Fold
              title={t('preferences.customSounds')}
              value={t('preferences.itemCount', {count: Object.values(draft.sounds).filter(Boolean).length})}
            >
              <Row help={t('preferences.soundTip')} label={t('settings.customSounds')} stack>
                <SoundGrid
                  fields={SOUND_FIELDS}
                  values={draft.sounds}
                  onChange={(key, value) => update({sounds: {...draft.sounds, [key]: value}})}
                />
              </Row>
            </Fold>
          </div>
        </Card>
        <Card id="hotkeys" title={t('settings.secHotkeys')} active={section === 'hotkeys'}>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.bind')}</h3>
              <Row
                immediate
                help={t('preferences.sessionTip')}
                label={t('settings.clipKey')}
                note={
                  status.hotkeys_available === false
                    ? {
                        text: t('settings.hotkeysUnavailable', {fix: inputGroupFix(status.platform)}),
                        tone: 'warning' as const,
                      }
                    : null
                }
              >
                <KeyCapture
                  value={draft.clipKey}
                  onUnsupported={() =>
                    notify({kind: 'error', title: t('settings.keyUnsupported'), tone: 'error', holdMs: 4000})
                  }
                  onCapture={(clipKey) => {
                    update({clipKey});
                    void persistNow(
                      {hotkeys: {clip: clipKey}},
                      () => say(t('settings.clipKeyNow', {key: clipKey})),
                      t('settings.errSaveKey'),
                    );
                  }}
                />
              </Row>
              <Row immediate label={t('settings.screenshotKey')}>
                <div className="key-pair">
                  <KeyCapture
                    value={draft.screenshotKey}
                    onUnsupported={() =>
                      notify({
                        kind: 'error',
                        title: t('settings.keyUnsupported'),
                        tone: 'error',
                        holdMs: 4000,
                      })
                    }
                    onCapture={(screenshotKey) => {
                      update({screenshotKey});
                      void persistNow(
                        {hotkeys: {screenshot: screenshotKey}},
                        () => say(t('settings.screenshotKeyNow', {key: screenshotKey})),
                        t('settings.errSaveKey'),
                      );
                    }}
                  />
                  {draft.screenshotKey ? (
                    <button
                      type="button"
                      className="btn btn-quiet btn-sm"
                      onClick={() => {
                        update({screenshotKey: ''});
                        void persistNow(
                          {hotkeys: {screenshot: ''}},
                          () => say(t('settings.screenshotKeyCleared')),
                          t('settings.errSaveKey'),
                        );
                      }}
                    >
                      {t('settings.clearKey')}
                    </button>
                  ) : null}
                </div>
              </Row>
              <Row immediate label={t('settings.keyOverlayKey')}>
                <div className="key-pair">
                  <KeyCapture
                    value={draft.keyOverlayKey}
                    onUnsupported={() =>
                      notify({
                        kind: 'error',
                        title: t('settings.keyUnsupported'),
                        tone: 'error',
                        holdMs: 4000,
                      })
                    }
                    onCapture={(keyOverlayKey) => {
                      update({keyOverlayKey});
                      void persistNow(
                        {hotkeys: {key_overlay: keyOverlayKey}},
                        () => say(t('settings.keyOverlayKeyNow', {key: keyOverlayKey})),
                        t('settings.errSaveKey'),
                      );
                    }}
                  />
                  {draft.keyOverlayKey ? (
                    <button
                      type="button"
                      className="btn btn-quiet btn-sm"
                      onClick={() => {
                        update({keyOverlayKey: ''});
                        void persistNow(
                          {hotkeys: {key_overlay: ''}},
                          () => undefined,
                          t('settings.errSaveKey'),
                        );
                      }}
                    >
                      {t('settings.clearKey')}
                    </button>
                  ) : null}
                </div>
              </Row>
              <Row label={t('settings.clipPresets')} stack help={t('settings.clipPresetsHelp')}>
                <ClipPresets
                  presets={draft.clipPresets}
                  onChange={(clipPresets) => update({clipPresets})}
                  onUnsupported={() =>
                    notify({kind: 'error', title: t('settings.keyUnsupported'), tone: 'error', holdMs: 4000})
                  }
                />
              </Row>
            </div>
            <Fold
              title={t('preferences.ignore')}
              value={t('preferences.itemCount', {
                count: draft.hotkeyBlocklist.split('\n').filter(Boolean).length,
              })}
            >
              <Row label={t('settings.blocklist')} stack help={t('settings.blocklistHelp')}>
                <TextArea
                  label={t('settings.blocklist')}
                  value={draft.hotkeyBlocklist}
                  placeholder="ggst.exe"
                  onChange={(hotkeyBlocklist) => update({hotkeyBlocklist})}
                />
              </Row>
            </Fold>
          </div>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.voice')}</h3>
              <Row
                help={t('preferences.voiceTip')}
                label={t('settings.voiceClipping')}
                note={
                  draft.voiceEnabled && status.voice?.error
                    ? {
                        text:
                          status.voice.error === 'vosk-not-installed'
                            ? t('settings.voiceErrVoskNotInstalled')
                            : status.voice.error === 'model-not-found'
                              ? t('settings.voiceErrModelNotFound')
                              : status.voice.error === 'model-init-failed'
                                ? t('settings.voiceErrModelInitFailed')
                                : status.voice.error === 'no-audio-capture-tool'
                                  ? t('settings.voiceErrNoCaptureTool')
                                  : status.voice.error === 'audio-spawn-failed'
                                    ? t('settings.voiceErrAudioSpawnFailed')
                                    : status.voice.error === 'audio-capture-stopped'
                                      ? t('settings.voiceErrAudioCaptureStopped')
                                      : status.voice.error,
                        tone: 'warning' as const,
                      }
                    : null
                }
              >
                <Toggle
                  label={t('settings.voiceClipping')}
                  checked={draft.voiceEnabled}
                  onChange={(voiceEnabled) => update({voiceEnabled})}
                />
              </Row>
              {draft.voiceEnabled ? (
                <>
                  <Row label={t('settings.voiceCustomPhrase')} help={t('settings.voiceCustomPhraseHelp')}>
                    <TextField
                      label={t('settings.voiceCustomPhrase')}
                      value={draft.voiceCustomPhrase}
                      placeholder={t('settings.voiceCustomPhrasePlaceholder')}
                      onChange={(voiceCustomPhrase) => update({voiceCustomPhrase})}
                    />
                  </Row>

                  <Row label={t('settings.voiceSensitivity')} help={t('settings.voiceSensitivityHelp')}>
                    <Slider
                      label={t('settings.voiceSensitivity')}
                      value={draft.voiceSensitivity}
                      min={20}
                      max={80}
                      step={5}
                      onChange={(voiceSensitivity) => update({voiceSensitivity})}
                      format={(v) => `${v}%`}
                    />
                  </Row>

                  <Row label={t('settings.voiceCooldown')} help={t('settings.voiceCooldownHelp')}>
                    <Slider
                      label={t('settings.voiceCooldown')}
                      value={draft.voiceCooldown}
                      min={1}
                      max={15}
                      step={0.5}
                      onChange={(voiceCooldown) => update({voiceCooldown})}
                      format={(v) => `${v}s`}
                    />
                  </Row>
                </>
              ) : null}
            </div>
          </div>
        </Card>
        <Card id="storage" title={t('settings.secStorage')} active={section === 'storage'}>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.location')}</h3>
              <Row label={t('settings.directory')}>
                <TextField
                  label={t('settings.directory')}
                  wide
                  value={draft.directory}
                  placeholder="~/Videos/Vice"
                  onChange={(directory) => update({directory})}
                />
              </Row>
              <Row label={t('settings.imageDirectory')}>
                <TextField
                  label={t('settings.imageDirectory')}
                  wide
                  value={draft.imageDirectory}
                  placeholder="~/Pictures/Vice"
                  onChange={(imageDirectory) => update({imageDirectory})}
                />
              </Row>
            </div>
          </div>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.tags')}</h3>
              <Row label={t('settings.tagWithGame')} help={t('settings.tagWithGameHelp')}>
                <Toggle
                  label={t('settings.tagWithGame')}
                  checked={draft.tagWithGame}
                  onChange={(tagWithGame) => update({tagWithGame})}
                />
              </Row>
              <Row label={t('settings.autoPlaylist')} help={t('settings.autoPlaylistHelp')}>
                <Toggle
                  label={t('settings.autoPlaylist')}
                  checked={draft.autoPlaylist}
                  onChange={(autoPlaylist) => update({autoPlaylist})}
                />
              </Row>
            </div>
            <Fold
              title={t('preferences.filename')}
              value={draft.clipNameTemplate.trim() || draft.sessionNameTemplate.trim() ? t('preferences.saved') : t('preferences.standard')}
            >
              <Row
                label={t('settings.clipFilename')}
                note={clipNameNote(draft)}
                help={
                  <>
                    {tNode('settings.clipFilenameHelp', {
                      n: <code>$n</code>,
                      date: <code>$date</code>,
                      time: <code>$time</code>,
                      game: <code>$game</code>,
                    })}
                  </>
                }
              >
                <TextField
                  label={t('settings.clipFilename')}
                  wide
                  mono
                  value={draft.clipNameTemplate}
                  placeholder="clip_$date_$time"
                  onChange={(clipNameTemplate) => update({clipNameTemplate})}
                />
              </Row>
              <Row
                label={t('settings.sessionFilename')}
                note={sessionNameNote(draft)}
                help={
                  <>
                    {tNode('settings.sessionFilenameHelp', {
                      n: <code>$n</code>,
                      date: <code>$date</code>,
                      time: <code>$time</code>,
                      game: <code>$game</code>,
                    })}
                  </>
                }
              >
                <TextField
                  label={t('settings.sessionFilename')}
                  wide
                  mono
                  value={draft.sessionNameTemplate}
                  placeholder="session_$date_$time"
                  onChange={(sessionNameTemplate) => update({sessionNameTemplate})}
                />
              </Row>
            </Fold>
            <Fold
              title={t('preferences.games')}
              value={t('preferences.itemCount', {
                count: draft.discordCustomGames.split('\n').filter(Boolean).length,
              })}
            >
              <Row
                label={t('settings.discordCustomGames')}
                stack
                help={
                  <>
                    {tNode('settings.discordCustomGamesHelp', {
                      format: <code>Display Name | match1, match2</code>,
                    })}
                  </>
                }
              >
                <TextArea
                  label={t('settings.discordCustomGames')}
                  rows={4}
                  value={draft.discordCustomGames}
                  placeholder={t('settings.discordCustomGamesPlaceholder')}
                  onChange={(discordCustomGames) => update({discordCustomGames})}
                />
              </Row>
            </Fold>
          </div>
        </Card>
        <Card id="sharing" title={t('settings.secSharing')} active={section === 'sharing'}>
          <p className="pref-explain">{t('preferences.port')}</p>
          <div className="pref-group">
            <h3>{t('preferences.links')}</h3>
            <Row help={t('settings.publicLinkHelp')} label={t('settings.publicLink')}>
              <Toggle
                label={t('settings.publicLink')}
                checked={draft.cloudflareTunnel}
                onChange={(cloudflareTunnel) => update({cloudflareTunnel})}
              />
            </Row>
            <Row help={t('preferences.sharingTip')} label={t('settings.shareDiscordFile')}>
              <Toggle
                label={t('settings.shareDiscordFile')}
                checked={draft.shareDiscordFile}
                onChange={(shareDiscordFile) => update({shareDiscordFile})}
              />
            </Row>
            <Row label={t('settings.discordMaxMb')}>
              <Select
                label={t('settings.discordMaxMb')}
                value={draft.discordMaxMb}
                onChange={(discordMaxMb) => update({discordMaxMb})}
                options={[
                  ['20', t('settings.discordSizeFree')],
                  ['50', t('settings.discordSizeBasic')],
                  ['1000', t('settings.discordSizeNitro')],
                ]}
              />
            </Row>
          </div>
          <Fold title={t('preferences.network')} value={draft.port}>
            <Row label={t('settings.port')}>
              <TextField
                label={t('settings.port')}
                mono
                type="number"
                min={1024}
                max={65535}
                value={draft.port}
                onChange={(port) => update({port: Number(port) || 0})}
              />
            </Row>
          </Fold>
        </Card>
        <Card id="discord" title={t('settings.secDiscord')} active={section === 'discord'}>
          <div className="pref-group">
            <h3>{t('preferences.presence')}</h3>
            <Row help={t('settings.discordEnabledHelp')} label={t('settings.discordEnabled')}>
              <Toggle
                label={t('settings.discordEnabled')}
                checked={draft.discordEnabled}
                onChange={(discordEnabled) => update({discordEnabled})}
              />
            </Row>
            <Row label={t('settings.discordGameIcons')}>
              <Toggle
                label={t('settings.discordGameIcons')}
                checked={draft.discordGameIcons}
                onChange={(discordGameIcons) => update({discordGameIcons})}
              />
            </Row>
          </div>
          <Fold
            title={t('preferences.branding')}
            value={draft.discordClientId ? t('preferences.saved') : t('preferences.standard')}
          >
            <Row label={t('settings.discordClientId')} help={t('settings.discordClientIdHelp')}>
              <TextField
                label={t('settings.discordClientId')}
                wide
                mono
                value={draft.discordClientId}
                placeholder={t('settings.discordClientIdPlaceholder')}
                onChange={(discordClientId) => update({discordClientId})}
              />
            </Row>
          </Fold>
        </Card>
        <Card id="overlay" title={t('settings.secOverlay')} active={section === 'overlay'}>
          <div className="pref-group">
            <h3>{t('preferences.keyboard')}</h3>
            <Row
              immediate
              label={t('settings.keyOverlay')}
              note={keyOverlayNote(status.key_overlay ?? null, draft.keyOverlay)}
            >
              <Toggle
                label={t('settings.keyOverlay')}
                checked={draft.keyOverlay}
                onChange={(keyOverlay) => {
                  update({keyOverlay});
                  void persistNow(
                    {overlay: {keys: keyOverlay}},
                    () => undefined,
                    t('settings.errSaveOverlay'),
                  );
                }}
              />
            </Row>
            <Row help={t('preferences.overTip')} label={t('settings.keyOverlayInClips')}>
              <Toggle
                label={t('settings.keyOverlayInClips')}
                checked={draft.keyOverlayInClips}
                onChange={(keyOverlayInClips) => update({keyOverlayInClips})}
              />
            </Row>
            <Row immediate label={t('settings.keyOverlayPosition')}>
              <div className="key-pair">
                <Select
                  label={t('settings.keyOverlayPosition')}
                  value={draft.keyOverlayPosition}
                  onChange={(keyOverlayPosition) => {
                    update({keyOverlayPosition});
                    void persistNow(
                      {overlay: {keys_position: keyOverlayPosition}},
                      () => undefined,
                      t('settings.errSaveOverlay'),
                    );
                  }}
                  options={[
                    ['bottom-left', t('settings.overlayBottomLeft')],
                    ['bottom-center', t('settings.overlayBottomCenter')],
                    ['bottom-right', t('settings.overlayBottomRight')],
                    ['top-left', t('settings.overlayTopLeft')],
                    ['top-right', t('settings.overlayTopRight')],
                    ['custom', t('settings.overlayCustom')],
                  ]}
                />
                <button
                  type="button"
                  className={status.key_overlay?.moving ? 'btn btn-sm' : 'btn btn-quiet btn-sm'}
                  disabled={!status.key_overlay?.running}
                  onClick={() => {
                    const moving = Boolean(status.key_overlay?.moving);
                    void api
                      .moveKeyOverlay(!moving)
                      .then(async () => {
                        if (!moving) return;
                        // The daemon saved where it was dropped. Take that into
                        // the draft and the baseline, or Save would put it back.
                        const fresh = await api.getConfig();
                        const position = String(fresh.overlay?.keys_position ?? draft.keyOverlayPosition);
                        update({keyOverlayPosition: position});
                        setBaseline((prev) => {
                          const merged = JSON.parse(prev) as Record<string, Record<string, unknown>>;
                          merged.overlay = {...(merged.overlay ?? {}), keys_position: position};
                          return JSON.stringify(merged);
                        });
                      })
                      .catch((err) => fail(t('settings.errSaveOverlay'), err));
                  }}
                >
                  {status.key_overlay?.moving ? t('settings.overlayDoneMoving') : t('settings.overlayMove')}
                </button>
              </div>
            </Row>
            <Row label={t('settings.keyOverlaySize')}>
              <Slider
                label={t('settings.keyOverlaySize')}
                value={draft.keyOverlayScale}
                min={50}
                max={200}
                step={10}
                onChange={(keyOverlayScale) => update({keyOverlayScale})}
                format={(v) => `${v}%`}
              />
            </Row>
            <Row immediate label={t('settings.keyOverlayLayout')}>
              <Select
                label={t('settings.keyOverlayLayout')}
                value={draft.keyOverlayLayout}
                onChange={(keyOverlayLayout) => {
                  update({keyOverlayLayout});
                  void persistNow(
                    {overlay: {keys_layout: keyOverlayLayout}},
                    () => undefined,
                    t('settings.errSaveOverlay'),
                  );
                }}
                options={[
                  ['azerty', t('settings.overlayLayoutAzerty')],
                  ['qwerty', t('settings.overlayLayoutQwerty')],
                ]}
              />
            </Row>
          </div>
          <Fold
            title={t('preferences.showKeys')}
            value={draft.keyOverlayHidden.length ? t('preferences.saved') : t('preferences.standard')}
          >
            <Row immediate label={t('settings.keyOverlayKeys')} stack>
              <KeyPicker
                hidden={draft.keyOverlayHidden}
                layout={draft.keyOverlayLayout}
                onChange={(keyOverlayHidden) => {
                  update({keyOverlayHidden});
                  void persistNow(
                    {overlay: {keys_hidden: keyOverlayHidden}},
                    () => undefined,
                    t('settings.errSaveOverlay'),
                  );
                }}
              />
            </Row>
          </Fold>
        </Card>
        <Card id="appearance" title={t('settings.secAppearance')} active={section === 'appearance'}>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.colours')}</h3>
              <Row immediate label={t('settings.language')}>
                <Select
                  label={t('settings.language')}
                  value={currentLocale()}
                  onChange={(name) => setLocale(name as LocaleName)}
                  options={availableLocales().map((name) => [name, LOCALE_LABELS[name]] as [string, string])}
                />
              </Row>
              <Row immediate label={t('settings.accent')}>
                <div className="swatches">
                  {ACCENT_NAMES.map((name) => (
                    <button
                      key={name}
                      type="button"
                      className="swatch"
                      data-active={accent === name || undefined}
                      style={{background: ACCENTS[name].base}}
                      title={t(`accents.${name}`)}
                      aria-label={t('settings.accentAria', {name: t(`accents.${name}`)})}
                      aria-pressed={accent === name}
                      onClick={() => choose(name)}
                    >
                      {accent === name ? <IconCheck size={13} /> : null}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="swatch swatch-custom"
                    data-active={accent === 'custom' || undefined}
                    // The seed's own derived accent once one is saved, so the
                    // swatch shows the colour it would apply rather than a
                    // permanent rainbow that says nothing about the choice.
                    style={customBase ? {background: customBase} : undefined}
                    title={t('accents.customTitle')}
                    aria-label={t('accents.customTitle')}
                    aria-pressed={accent === 'custom'}
                    onClick={() => setPicking(true)}
                  >
                    {accent === 'custom' ? <IconCheck size={13} /> : <IconPlus size={13} />}
                  </button>
                  {matugenColors ? (
                    <button
                      type="button"
                      className="swatch"
                      data-active={accent === 'matugen' || undefined}
                      style={{background: matugenColors.primary}}
                      title={t('accents.matugen')}
                      aria-label={t('accents.matugen')}
                      aria-pressed={accent === 'matugen'}
                      onClick={chooseMatugen}
                    >
                      {accent === 'matugen' ? <IconCheck size={13} /> : null}
                    </button>
                  ) : null}
                </div>
              </Row>
              <Row
                immediate
                help={t('preferences.effectsTip')}
                label={t('settings.effects')}
                note={effectsNote(effects) ? {text: effectsNote(effects)} : null}
              >
                <Select
                  label={t('settings.effects')}
                  value={effects}
                  onChange={(mode) => setEffectsMode(mode as EffectsMode)}
                  options={EFFECTS_MODES.map(
                    (m) => [m, t(`settings.effects${m[0].toUpperCase()}${m.slice(1)}`)] as [string, string],
                  )}
                />
              </Row>
            </div>
          </div>
          <div className="subsection">
            <div className="pref-group">
              <h3>{t('preferences.window')}</h3>
              <Row help={t('settings.closeToTrayHelp')} label={t('settings.closeToTray')}>
                <Toggle
                  label={t('settings.closeToTray')}
                  checked={draft.closeToTray}
                  onChange={(closeToTray) => update({closeToTray})}
                />
              </Row>
            </div>
            <Fold
              title={t('preferences.preview')}
              value={draft.hardwareDecode ? t('preferences.saved') : t('preferences.standard')}
            >
              <Row help={t('preferences.windowRestart')} label={t('settings.hardwareDecode')}>
                <Toggle
                  label={t('settings.hardwareDecode')}
                  checked={draft.hardwareDecode}
                  onChange={(hardwareDecode) => update({hardwareDecode})}
                />
              </Row>
            </Fold>
            <div className="pref-group">
              <h3>{t('preferences.updates')}</h3>
              <Row label={t('settings.checkForUpdates')} help={t('settings.checkForUpdatesHelp')}>
                <Toggle
                  label={t('settings.checkForUpdates')}
                  checked={draft.checkForUpdates}
                  onChange={(checkForUpdates) => update({checkForUpdates})}
                />
              </Row>
              <Row label={t('preferences.manual')}>
                <button
                  type="button"
                  className="btn btn-quiet btn-sm"
                  disabled={checkingUpdate}
                  onClick={() => {
                    setCheckingUpdate(true);
                    void api
                      .checkUpdate()
                      .then((result) => {
                        const info = result as {update?: {version?: string} | null};
                        say(
                          info?.update?.version
                            ? t('settings.updateAvailable', {version: info.update.version})
                            : t('settings.upToDate'),
                        );
                      })
                      .catch((err) => fail(t('settings.errCheckUpdate'), err))
                      .finally(() => setCheckingUpdate(false));
                  }}
                >
                  {checkingUpdate ? t('settings.checking') : t('settings.checkNow')}
                </button>
              </Row>
            </div>
          </div>
        </Card>
      </div>

      <div className="save-bar" data-dirty={dirty || undefined}>
        <span className="save-state">
          {dirty ? (
            t('settings.unsaved')
          ) : (
            <>
              <IconCheck size={13} /> {t('settings.allSaved')}
            </>
          )}
        </span>
        <button type="button" className="btn btn-quiet btn-sm" onClick={revert} disabled={!dirty || saving}>
          {t('settings.discard')}
        </button>
        <button type="button" className="btn btn-sm" onClick={() => void save()} disabled={!dirty || saving}>
          {saving ? t('settings.saving') : t('settings.saveSettings')}
        </button>
      </div>

      <Modal open={wfMicPrompt} title={t('settings.wfMicTitle')} onClose={() => setWfMicPrompt(false)}>
        <p>{t('settings.wfMicBody')}</p>
        <div className="choice-list">
          <button
            type="button"
            className="choice"
            onClick={() => {
              setWfMicPrompt(false);
              void setMic(true, 'backend_fallback');
            }}
          >
            <b>{t('settings.wfMicChoiceBoth')}</b>
            <span>{t('settings.wfMicChoiceBothBody')}</span>
          </button>
          <button
            type="button"
            className="choice"
            onClick={() => {
              setWfMicPrompt(false);
              void setMic(true, 'mic_only');
            }}
          >
            <b>{t('settings.wfMicChoiceMic')}</b>
            <span>{t('settings.wfMicChoiceMicBody')}</span>
          </button>
        </div>
      </Modal>

      <Modal
        open={restartNeeded}
        title={t('settings.restartTitle')}
        onClose={() => setRestartNeeded(false)}
        footer={
          <button type="button" className="btn" onClick={() => setRestartNeeded(false)}>
            {t('common.gotIt')}
          </button>
        }
      >
        <p>{t('settings.restartBody')}</p>
      </Modal>

      <AccentPicker
        open={picking}
        initial={seed}
        onCancel={() => setPicking(false)}
        onConfirm={(next) => {
          chooseCustom(next);
          setPicking(false);
        }}
      />
    </div>
  );
}

function Fold({
  title,
  value,
  open,
  children,
}: {
  title: string;
  value: React.ReactNode;
  open?: boolean;
  children: React.ReactNode;
}) {
  return (
    <details className="pref-fold" open={open}>
      <summary>
        <span>{title}</span>
        <small>{value}</small>
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          aria-hidden="true"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
      </summary>
      {children}
    </details>
  );
}

function Card({
  id,
  title,
  active,
  children,
}: {
  id: string;
  title: string;
  active: boolean;
  children: React.ReactNode;
}) {
  return (
    <section className="settings-card" id={`settings-${id}`} hidden={!active} aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function ClipPresets({
  presets,
  onChange,
  onUnsupported,
}: {
  presets: ClipPreset[];
  onChange: (next: ClipPreset[]) => void;
  onUnsupported: () => void;
}) {
  const patch = (uid: string, values: Partial<ClipPreset>) =>
    onChange(presets.map((p) => (p.uid === uid ? {...p, ...values} : p)));

  return (
    <div className="presets">
      {presets.map((preset) => (
        <div className="preset-row" key={preset.uid}>
          <KeyCapture
            compact
            value={preset.key}
            onUnsupported={onUnsupported}
            onCapture={(key) => patch(preset.uid, {key})}
          />
          <input
            className="text-input preset-duration"
            type="number"
            min={5}
            max={600}
            step={5}
            value={preset.duration}
            aria-label={t('settings.presetDuration')}
            onChange={(e) => patch(preset.uid, {duration: Number(e.target.value)})}
          />
          <span className="preset-unit mono">s</span>
          <button
            type="button"
            className="preset-remove"
            title={t('settings.presetRemove')}
            aria-label={t('settings.presetRemove')}
            onClick={() => onChange(presets.filter((p) => p.uid !== preset.uid))}
          >
            <IconClose size={12} />
          </button>
        </div>
      ))}
      <button
        type="button"
        className="btn btn-quiet btn-sm"
        onClick={() => onChange([...presets, newClipPreset()])}
      >
        {t('settings.presetAdd')}
      </button>
    </div>
  );
}

/**
 * A saved value the backend is not listing right now is still a saved value.
 * Dropping it to Auto here wrote display=null on the next save and destroyed a
 * monitor set by hand, which is the only way to reach one gpu-screen-recorder
 * will not enumerate (#160). The audio pickers below do the same.
 */
function resolutionOptions(): Array<[string, string]> {
  return RESOLUTION_PRESETS.map(([value, key]) => [value, value ? key : t('settings.resolutionAuto')]);
}

function displayOptions(draft: Draft, info: DisplayInfo): Array<[string, string]> {
  const listed = usableDisplays(info);
  const options: Array<[string, string]> = [
    ['', t('settings.displayAuto')],
    ...listed.map((d) => [d.id, d.label || d.id] as [string, string]),
  ];
  if (draft.display && !listed.some((d) => d.id === draft.display)) {
    options.push([draft.display, t('settings.savedOption', {id: draft.display})]);
  }
  return options;
}

function displayNote(draft: Draft, info: DisplayInfo): RowNote {
  const listed = usableDisplays(info);
  if (draft.display && !listed.some((d) => d.id === draft.display)) {
    return {
      text: t('settings.displayMissing', {id: draft.display}),
      tone: 'warning',
    };
  }
  if (info.warning) return {text: t('settings.displayWarning', {warning: info.warning}), tone: 'warning'};
  if (!listed.length) {
    return {text: t('settings.displayNone'), tone: 'warning'};
  }
  return {text: t('settings.displayHelp')};
}

/**
 * Defence in depth: drop anything whose id or label reads like a recorder
 * diagnostic. The backend filters these already, but a new error format
 * slipping through should show "no displays" rather than an option that
 * breaks recording when picked.
 */
function usableDisplays(info: DisplayInfo) {
  const looksLikeError = (value: string | undefined) => {
    const v = String(value || '').toLowerCase();
    return (
      v.startsWith('gsr error') ||
      v.startsWith('error:') ||
      v.includes('for_each_active_monitor') ||
      v.includes('failed to open')
    );
  };
  return (info.displays ?? []).filter((d) => !(looksLikeError(d.id) || looksLikeError(d.label)));
}

function sourceKind(source: AudioSource): string {
  if (source.kind) return source.kind;
  const id = source.id || '';
  if (id === 'default_input' || (id.startsWith('device:') && !id.endsWith('.monitor'))) return 'input';
  if (id.startsWith('app:') || id.startsWith('app-inverse:')) return 'app';
  return 'monitor';
}

function groupedSourceOptions(selected: string, sources: AudioSource[]) {
  const list = sources.length ? sources : [{id: 'default_output', label: t('settings.defaultOutput')}];
  const groups: Array<{group: string; options: Array<[string, string]>}> = [];
  const kinds: Array<[string, string]> = [
    ['monitor', t('settings.groupDesktopAudio')],
    ['input', t('settings.groupMicrophones')],
    ['app', t('settings.groupApplications')],
  ];
  for (const [kind, label] of kinds) {
    const members = list.filter((s) => sourceKind(s) === kind);
    if (members.length) {
      groups.push({group: label, options: members.map((s) => [s.id, s.label || s.id])});
    }
  }
  const known = new Set(kinds.map(([kind]) => kind));
  const rest = list.filter((s) => !known.has(sourceKind(s)));
  if (rest.length)
    groups.push({group: t('settings.groupOther'), options: rest.map((s) => [s.id, s.label || s.id])});
  if (selected && !list.some((s) => s.id === selected)) {
    groups.push({
      group: t('settings.groupSaved'),
      options: [[selected, t('settings.savedOption', {id: selected})]],
    });
  }
  return groups;
}

function micSourceOptions(selected: string, sources: AudioSource[]): Array<[string, string]> {
  const inputs = sources.filter((s) => sourceKind(s) === 'input');
  if (!inputs.some((s) => s.id === 'default_input')) {
    inputs.unshift({id: 'default_input', label: t('settings.defaultInput')});
  }
  const options = inputs.map((s) => [s.id, s.label || s.id] as [string, string]);
  if (selected && !inputs.some((s) => s.id === selected)) {
    options.push([selected, t('settings.savedOption', {id: selected})]);
  }
  return options;
}

function desktopSourceNote(draft: Draft, info: {sources: AudioSource[]; warning?: string | null}): RowNote {
  if (draft.audioTracks.length > 0) return {text: t('settings.desktopSourceUnused'), tone: 'warning'};
  const source = info.sources.find((s) => s.id === draft.desktopSource);
  if (source && sourceKind(source) === 'input') {
    return {
      text: t('settings.desktopSourceIsMic'),
      tone: 'warning',
    };
  }
  if (draft.desktopSource && info.sources.length && !source) {
    return {
      text: info.warning || t('settings.desktopSourceMissing'),
      tone: 'warning',
    };
  }
  return {text: t('settings.desktopSourceHelp')};
}

function clipNameNote(draft: Draft): RowNote | null {
  const template = draft.clipNameTemplate.trim();
  if (!template) return null;
  const name = renderClipName(template, 4, 'Overwatch-2', new Date());
  return name
    ? {text: t('settings.clipFilenameNext', {name}), tone: 'accent'}
    : {text: t('settings.clipFilenameEmpty'), tone: 'warning'};
}

function sessionNameNote(draft: Draft): RowNote | null {
  const template = draft.sessionNameTemplate.trim();
  if (!template) return null;
  const name = renderClipName(template, 4, 'Overwatch-2', new Date());
  return name
    ? {text: t('settings.sessionFilenameNext', {name}), tone: 'accent'}
    : {text: t('settings.sessionFilenameEmpty'), tone: 'warning'};
}

/** Why the overlay is not on screen, when it should be. */
function keyOverlayNote(state: KeyOverlayState | null, wanted: boolean): RowNote | undefined {
  if (!wanted || !state?.error) return undefined;
  const text = {
    'no-layer-shell': t('settings.overlayNoLayerShell'),
    'no-gtk': t('settings.overlayNoGtk'),
    'no-display': t('settings.overlayNoDisplay'),
    crashed: t('settings.overlayCrashed'),
  }[state.error];
  return {text, tone: 'warning'};
}

function SectionGlyph({name}: {name: SectionId}) {
  const drawings: Record<SectionId, string> = {
    recording:
      'M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
    audio: 'M3 10v4M7 6v12M12 3v18M17 7v10M21 9v6',
    hotkeys: 'M2 6h20v12H2zM6 10h.1M10 10h.1M14 10h.1M18 10h.1M8 14h8',
    storage: 'M3 5h7l2 3h9v11H3z',
    sharing:
      'M8 10l8-4M8 14l8 4M8 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 19a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
    discord: 'M4 4h16v12H9l-5 4zM8 10h.1M12 10h.1M16 10h.1',
    overlay: 'M3 5h18v14H3zM11 11h7v5h-7z',
    appearance: 'M21 11a9 9 0 1 0-9 10c3 0 4-2 2-4s0-3 2-3q5 0 5-3zM7 11h.1M10 7h.1M15 8h.1',
  };
  return (
    <svg
      viewBox="0 0 24 24"
      width={20}
      height={20}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={drawings[name]} />
    </svg>
  );
}
