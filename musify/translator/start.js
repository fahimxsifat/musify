// SPDX-License-Identifier: MIT
// What the translation engine expects around it, and the way to use it. It runs before engine.js.

var self = globalThis;
var performance = { now: () => Date.now() };
var console = { log() {}, info() {}, debug() {}, warn() {}, error() {} };
var crypto = { getRandomValues: (bytes) => bytes.map(() => Math.random() * 256) };

// In Firefox the browser itself does this part; elsewhere the engine has its own way.
var MATRICES = {
  int8_prepare_a: 'int8PrepareAFallback', int8_prepare_b: 'int8PrepareBFallback', int8_prepare_b_from_transposed: 'int8PrepareBFromTransposedFallback',
  int8_prepare_b_from_quantized_transposed: 'int8PrepareBFromQuantizedTransposedFallback', int8_prepare_bias: 'int8PrepareBiasFallback',
  int8_multiply_and_add_bias: 'int8MultiplyAndAddBiasFallback', int8_select_columns_of_b: 'int8SelectColumnsOfBFallback',
};

var Module = {
  instantiateWasm(needs, ready) {
    const matrices = Object.fromEntries(Object.entries(MATRICES).map(([name, own]) => [name, (...values) => Module.asm[own](...values)]));
    const instance = new WebAssembly.Instance(new WebAssembly.Module(ENGINE), { ...needs, wasm_gemm: matrices });
    ENGINE = null;
    ready(instance);
    return instance.exports;
  },
};

var models = [];

function hold(bytes, alignment) {
  const memory = new Module.AlignedMemory(bytes.byteLength, alignment);
  memory.getByteArrayView().set(bytes);
  return memory;
}

function load(model, shortlist, vocabs) {
  const words = new Module.AlignedMemoryList();
  for (const vocab of vocabs) words.push_back(hold(vocab, 64));
  const how = {
    'beam-size': 1, normalize: '1.0', 'word-penalty': 0, 'max-length-break': 128, 'mini-batch-words': 1024, workspace: 128, 'max-length-factor': '2.0',
    'skip-cost': true, 'cpu-threads': 0, quiet: true, 'quiet-translation': true, 'gemm-precision': 'int8shiftAlphaAll', alignment: 'soft',
  };
  const text = Object.entries(how).map(([name, value]) => `${name}: ${value}\n`).join('');
  models.push(new Module.TranslationModel(text, hold(model, 256), hold(shortlist, 64), words, null));
}

function translate(lines) {
  if (!lines.length) return [];
  const service = new Module.BlockingService({ cacheSize: 0 });
  const [texts, options] = [new Module.VectorString(), new Module.VectorResponseOptions()];
  for (const line of lines) { texts.push_back(line); options.push_back({ alignment: false, html: false, qualityScores: false }); }
  const answers = models.length > 1 ? service.translateViaPivoting(...models, texts, options) : service.translate(models[0], texts, options);
  return lines.map((_, i) => answers.get(i).getTranslatedText());
}
