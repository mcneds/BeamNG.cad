import { beamModelScene, beamCalibrationScene, sheetScene, suspensionScene, type BeamModelStage, type SheetMode } from './physical-model-scenes';

class PhysicalModelExplorer extends HTMLElement {
  private events?: AbortController;
  private loadN = 100;
  private fitted = false;
  private beamStage: BeamModelStage = 'loaded';
  private sheetMode: SheetMode = 'push';
  private travelMm = 40;
  private mountPercent = 80;
  private compareMass = false;

  connectedCallback() {
    this.events?.abort();
    this.events = new AbortController();
    const signal = this.events.signal;
    this.querySelectorAll<HTMLButtonElement>('button[data-step]').forEach(button => {
      button.disabled = false;
      button.addEventListener('click', () => this.selectStep(Number(button.dataset.step)), { signal });
    });
    this.querySelectorAll<HTMLInputElement>('input[type=range]').forEach(input => {
      input.disabled = false;
      input.addEventListener('input', () => {
        if (input.hasAttribute('data-load')) this.loadN = Number(input.value);
        if (input.hasAttribute('data-travel')) this.travelMm = Number(input.value);
        if (input.hasAttribute('data-mount')) this.mountPercent = Number(input.value);
        this.render();
      }, { signal });
    });
    this.render();
    this.dataset.ready = 'true';
  }

  private selectStep(step: number) {
    if (this.dataset.kind === 'beam-model') {
      this.beamStage = (['geometry', 'element', 'loaded'] as const)[step];
    } else if (this.dataset.kind === 'beam-calibration') {
      this.loadN = step === 0 ? 0 : this.loadN || 100;
      if (step !== 0) this.fitted = step === 2;
    } else if (this.dataset.kind === 'sheet') {
      this.sheetMode = (['flat', 'pull', 'push'] as const)[step];
    } else {
      this.compareMass = step === 2;
      if (!this.compareMass) {
        this.mountPercent = step === 0 ? 80 : 40;
      }
    }
    this.render();
  }

  private render() {
    const kind = this.dataset.kind;
    const scene = kind === 'beam-model' ? beamModelScene(this.beamStage, this.loadN)
      : kind === 'beam-calibration' ? beamCalibrationScene(this.loadN, this.fitted)
      : kind === 'sheet' ? sheetScene(this.sheetMode)
      : suspensionScene(this.travelMm, this.mountPercent, this.compareMass);
    this.querySelector('[data-model-scene]')!.innerHTML = scene.html;
    this.querySelector('[data-model-observation]')!.textContent = scene.description;
    const selected = kind === 'beam-model' ? ['geometry', 'element', 'loaded'].indexOf(this.beamStage)
      : kind === 'beam-calibration' ? (this.loadN === 0 ? 0 : this.fitted ? 2 : 1)
      : kind === 'sheet' ? ['flat', 'pull', 'push'].indexOf(this.sheetMode)
      : this.compareMass ? 2 : this.mountPercent < 60 ? 1 : 0;
    this.querySelectorAll<HTMLButtonElement>('button[data-step]').forEach(button =>
      button.setAttribute('aria-pressed', String(Number(button.dataset.step) === selected)));
    const write = (selector: string, value: string) => {
      const element = this.querySelector(selector);
      if (element) element.textContent = value;
    };
    const slider = (selector: string, value: number, label: string) => {
      const input = this.querySelector<HTMLInputElement>(selector);
      if (input) {
        input.value = String(value);
        input.setAttribute('aria-valuetext', label);
      }
    };
    write('[data-load-label]', this.loadN + ' N');
    write('[data-travel-label]', this.travelMm + ' mm');
    write('[data-mount-label]', this.mountPercent + '% from the pivot');
    slider('[data-load]', this.loadN, this.loadN + ' newtons');
    slider('[data-travel]', this.travelMm, this.travelMm + ' millimetres');
    slider('[data-mount]', this.mountPercent, this.mountPercent + ' percent of arm length from the pivot');
    const inputs = this.querySelector<HTMLElement>('[data-suspension-inputs]');
    if (inputs) inputs.hidden = this.compareMass;
    if (kind === 'beam-model') {
      this.querySelector<HTMLElement>('[data-beam-inputs]')!.hidden = this.beamStage !== 'loaded';
      this.querySelector<HTMLElement>('[data-model-legend]')!.hidden = this.beamStage !== 'loaded';
    }
  }

  disconnectedCallback() { this.events?.abort(); }
}

if (!customElements.get('cad-physical-model')) customElements.define('cad-physical-model', PhysicalModelExplorer);
