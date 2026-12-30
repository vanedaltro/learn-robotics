import { br } from '../palco.js';
import { sorteador } from '../estimacao/_comum.js';

export const descricao = 'Sessenta carrinhos com motores diferentes atravessam uma pista com uma subida curta. Quem dirige é uma cópia do professor, que erra logo na subida. No trecho amarelo, o professor assume.';
export const dica = 'Primeiro deixe o trecho em zero e veja onde os carrinhos vermelhos param. Depois leve o trecho amarelo até lá. O resto da pista não precisa de ajuda.';
export const opcoes = { plano: true, altura: 2.7, alvo: [2, 0, 0.9], proporcao: 1.6 };

const DE = 0.36, ATE = 0.46, PISTA = 4, V = 0.25, H = 0.008, MANCHAS = 30, N = 60;
/** Quanto a gravidade freia, em m/s²: a subida de 16 mm do capítulo 8.18. */
export const ladeira = (x) => (x > DE && x < ATE ? ((9.81 * 0.016 * Math.PI) / 0.2) * Math.sin((Math.PI * (x - DE)) / 0.1) : 0);
export const professor = (x, v) => ladeira(x) + 4 * (V - v);
const olhos = (x, v) => [...Array.from({ length: MANCHAS }, (_, i) => Math.exp(-0.5 * ((x - (PISTA * i) / (MANCHAS - 1)) / 0.13) ** 2)), V - v];

/** Mínimos quadrados pela eliminação de Gauss nas equações normais. A subida conta `repete` vezes. */
export function estudar(repete, exemplos = 6000) {
  const s = sorteador(5), n = MANCHAS + 1, M = Array.from({ length: n }, (_, i) => Array.from({ length: n + 1 }, (__, j) => (i === j ? 1e-6 : 0)));
  for (let e = 0; e < exemplos; e++) {
    const x = PISTA * s.uniforme(), v = V + 0.05 * s.normal(), f = olhos(x, v), u = professor(x, v), peso = x > DE && x < ATE ? repete : 1;
    for (let i = 0; i < n; i++) { if (Math.abs(f[i]) < 1e-9) continue; for (let j = 0; j < n; j++) M[i][j] += peso * f[i] * f[j]; M[i][n] += peso * f[i] * u; }
  }
  for (let c = 0; c < n; c++) {
    let q = c; for (let i = c; i < n; i++) if (Math.abs(M[i][c]) > Math.abs(M[q][c])) q = i;
    [M[c], M[q]] = [M[q], M[c]];
    for (let i = 0; i < n; i++) { if (i === c) continue; const k = M[i][c] / M[c][c]; for (let j = c; j <= n; j++) M[i][j] -= k * M[c][j]; }
  }
  return M.map((linha, i) => linha[n] / linha[i]);
}

export default function (p) {
  const { COR, THREE } = p, ALTO = 14; // a subida é desenhada 14 vezes mais alta
  const piso = (x) => ALTO * (x <= DE ? 0 : x >= ATE ? 0.016 : 0.008 * (1 - Math.cos((Math.PI * (x - DE)) / 0.1)));
  p.linha(Array.from({ length: 401 }, (_, i) => [i / 100, 0, piso(i / 100)]), COR.claro, 3);
  const faixa = p.caixote(1, 0.01, 0.62, COR.amarelo); faixa.material.transparent = true; faixa.material.opacity = 0.28; faixa.position.set(0, 0.5, 0.31);
  const nomeFaixa = p.rotulo('professor', [0, 0, 0.7], COR.amarelo);
  const BASE = 1.2, eixo = (x, u) => [x, 0, BASE + 0.27 * u];
  p.linha([[0, 0, BASE], [PISTA, 0, BASE]], COR.apagado, 1); p.rotulo('força que cada um faz ao longo da pista', [2.45, 0, 1.75]);
  const XS = Array.from({ length: 267 }, (_, i) => (PISTA * i) / 266);
  p.linha(XS.map((x) => eixo(x, professor(x, V))), COR.laranja, 3); p.rotulo('professor', [0.8, 0, 1.95], COR.laranja);
  const curva = p.linha([], COR.turquesa, 3); p.rotulo('cópia', [0.14, 0, 1.55], COR.turquesa);
  const carros = p.adicionar(new THREE.InstancedMesh(new THREE.BoxGeometry(0.06, 0.03, 0.045), new THREE.MeshBasicMaterial({ color: 0xffffff }), N)), mat = new THREE.Matrix4(), cor = new THREE.Color();
  carros.frustumCulled = false; carros.setColorAt(0, cor);

  const inicio = p.faixa('Professor assume em', { min: 0, max: 3.8, passo: 0.02, valor: 0, unidade: 'm', aoMudar: muda }), tamanho = p.faixa('Por mais', { min: 0, max: 1, passo: 0.02, valor: 0, unidade: 'm', aoMudar: muda });
  const repete = p.faixa('Subida repetida na aula', { min: 1, max: 10, passo: 1, valor: 1, unidade: 'vezes', aoMudar: () => { aluno = estudar(repete.valor); desenhaCopia(); p.recomecar(); } });
  const lc = p.leitura('Pararam na pista'), lt = p.leitura('Chegaram ao fim');
  let aluno = estudar(1), frota = [];
  const pede = (x, v) => olhos(x, v).reduce((s, f, i) => s + f * aluno[i], 0);
  function desenhaCopia() { curva.pontos(XS.map((x) => eixo(x, pede(x, V)))); }
  function muda() {
    faixa.visible = nomeFaixa.visible = tamanho.valor > 0; faixa.scale.x = Math.max(0.001, tamanho.valor); faixa.position.x = inicio.valor + tamanho.valor / 2; nomeFaixa.position.x = Math.max(0.22, faixa.position.x);
    p.recomecar();
  }
  p.inicio(() => { const s = sorteador(11); frota = Array.from({ length: N }, (_, i) => ({ x: -0.02 * i * V, v: V, forca: 0.75 + 0.35 * s.uniforme(), linha: i % 6, parou: false })); });
  p.fisica(H / 2, () => { // duas vezes mais rápido que o real
    for (const c of frota) {
      if (c.parou || c.x >= PISTA) continue;
      if (c.x < 0) { c.x += V * H; continue; }
      const ajuda = c.x >= inicio.valor && c.x < inicio.valor + tamanho.valor, u = ajuda ? professor(c.x, c.v) : pede(c.x, c.v);
      c.v += H * (c.forca * u - ladeira(c.x));
      if (c.v < 0) { c.parou = true; c.v = 0; }
      c.x += H * c.v;
    }
  });
  p.quadro(() => {
    frota.forEach((c, i) => {
      const x = Math.min(PISTA, Math.max(0, c.x));
      carros.setMatrixAt(i, mat.makeTranslation(x, 0.2 + 0.01 * c.linha, piso(x) + 0.03 + 0.058 * c.linha)); carros.setColorAt(i, cor.setHex(c.parou ? COR.vermelho : COR.turquesa));
    });
    carros.instanceMatrix.needsUpdate = carros.instanceColor.needsUpdate = true;
    lc(`${frota.filter((c) => c.parou).length} de ${N}`); lt(br(frota.filter((c) => c.x >= PISTA).length, 0));
  });
  desenhaCopia(); muda();
}
