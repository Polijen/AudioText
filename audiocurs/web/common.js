// Shared by the friend's page and the page on this computer.
function make(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && !key.startsWith('aria')) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter(c => c !== null && c !== undefined));
  return node;
}

let sampleAudio = null, sampleButton = null;
function stopSample() {
  if (sampleAudio) sampleAudio.pause();
  if (sampleButton) sampleButton.textContent = sampleButton.dataset.idle;
  sampleAudio = sampleButton = null;
}

/** Voice list with a listen button for each voice. sampleUrl(id) returns, or promises, an audio address. */
function voicePicker(container, voices, choice, words, sampleUrl) {
  container.className = 'voices';
  container.replaceChildren(...['ro', 'multi', 'offline'].map(group => {
    const field = group === 'offline' ? 'offline' : 'online';
    return make('fieldset', {}, make('legend', {}, words[group]), ...voices.filter(v => v.group === group).map(v => {
      const name = `${v.name}, ${words[v.gender]}`;
      const listen = make('button', { type: 'button', 'aria-label': `${words.listen}: ${name}` }, words.listen);
      listen.dataset.idle = words.listen;
      listen.addEventListener('click', async () => {
        const same = sampleButton === listen;
        stopSample();
        if (same) return;
        sampleButton = listen;
        listen.textContent = words.loading;
        try {
          const url = await sampleUrl(v.id);
          if (sampleButton !== listen) return;
          sampleAudio = new Audio(url);
          sampleAudio.addEventListener('ended', stopSample);
          await sampleAudio.play();
          listen.textContent = words.stop;
        } catch (error) {
          if (sampleButton === listen) stopSample();
          words.failed(error);
        }
      });
      return make('div', { className: 'voice' }, listen, make('label', {},
        make('input', { type: 'radio', name: field, value: v.id, checked: choice && choice[field] === v.id }),
        make('span', {}, make('b', {}, v.name), ' ', make('span', { className: 'soft' }, words[v.gender]))));
    }));
  }));
}

function pickedVoice(container, field) {
  const input = container.querySelector(`input[name="${field}"]:checked`);
  return input ? input.value : null;
}

/** One player for the whole page. It continues with the next part by itself. */
class Player {
  constructor(box, words) {
    this.audio = make('audio', { controls: true, preload: 'auto' });
    this.title = make('p', { 'aria-live': 'polite' });
    this.speeds = [0.8, 1, 1.25, 1.5].map(speed => make('button', {
      type: 'button', 'aria-pressed': String(speed === 1), 'aria-label': `${words.speed} ${speed}`,
      onclick: () => {
        this.speed = speed;
        this.audio.playbackRate = speed;
        this.speeds.forEach(b => b.setAttribute('aria-pressed', String(Number(b.value) === speed)));
      }, value: speed
    }, `${speed}×`));
    const jump = (seconds, label) => make('button', { type: 'button', 'aria-label': label, onclick: () => { this.audio.currentTime += seconds; } },
      `${seconds > 0 ? '+' : '−'}${Math.abs(seconds)} s`);
    this.box = box;
    this.words = words;
    this.speed = 1;
    this.audio.addEventListener('ended', () => { if (this.list && this.list[this.index + 1]) this.play(this.list, this.index + 1); });
    box.className = 'player';
    box.replaceChildren(this.title, this.audio, make('div', { className: 'row' }, jump(-15, words.back), jump(15, words.forward), ...this.speeds));
    box.hidden = true;
  }

  close() {
    this.audio.pause();
    this.audio.removeAttribute('src');
    this.list = null;
    this.box.hidden = true;
  }

  /** list: [{title, url: () => address or promise}] */
  async play(list, index) {
    stopSample();
    Object.assign(this, { list, index });
    const item = list[index];
    this.box.hidden = false;
    this.audio.pause();
    this.title.textContent = `${this.words.loading} ${item.title}`;
    try {
      const url = await item.url();
      if (this.list !== list || this.index !== index) return;
      this.audio.src = url;
      this.audio.playbackRate = this.audio.defaultPlaybackRate = this.speed;
      this.title.textContent = item.title;
      await this.audio.play();
    } catch (error) {
      if (error.name !== 'AbortError' && this.list === list && this.index === index) this.title.textContent = this.words.failed;
    }
  }
}
