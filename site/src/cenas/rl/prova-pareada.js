import { br } from '../palco.js';
import { sorteador } from '../estimacao/_comum.js';

export const descricao = 'Cada quadradinho é um robô da prova final. Cinza ficou de pé com os dois controles, cinza-claro caiu com os dois, laranja caiu só com a rede e turquesa só com o rival. O teste do sinal olha apenas os coloridos.';
export const dica = 'Escolha o degrau contra o NMPC: 35 a 49 não basta. Depois volte à rampa contra o LQR e diminua a prova para 100 robôs: a vantagem que existe some da vista.';
export const opcoes = { plano: true, altura: 2.35, alvo: [0, 0, 0], proporcao: 1.75 };

const CENAS = ['rampa', 'lombada', 'degrau', 'meia rampa', 'lateral', 'plano', '50% além'], ROBOS = [1800, 1800, 1800, 600, 1800, 600, 1800], QUEDAS = [27, 159, 59, 3, 82, 0, 353];
/** Só a rede caiu, só o rival caiu: prova final de 29/12/2026, rede da semente 0 (politicas/prova_memoria.json). */
export const PARES = {
  LQR: [[4, 24], [49, 78], [43, 73], [2, 51], [17, 32], [0, 1], [80, 147]],
  'MPC preciso': [[3, 77], [25, 123], [32, 71], [2, 66], [19, 39], [0, 7], [11, 424]],
  'MPC seguro': [[2, 20], [44, 113], [38, 76], [2, 62], [21, 29], [0, 0], [61, 185]],
  NMPC: [[0, 61], [11, 225], [35, 49], [0, 78], [17, 35], [0, 13], [8, 546]],
  PID: [[8, 344], [26, 428], [35, 359], [1, 266], [23, 215], [0, 90], [27, 946]],
};
/** Valor-p dos dois lados do teste do sinal, somado por logaritmos para não estourar. */
export function sinal(a, b) {
  const n = a + b; if (!n) return 1;
  let log = -n * Math.LN2, soma = 0;
  for (let k = 0; k <= Math.min(a, b); k++) { soma += Math.exp(log); log += Math.log((n - k) / (k + 1)); }
  return Math.min(1, 2 * soma);
}

export default function (p) {
  const { COR, THREE } = p, COLUNAS = 60, LADO = 0.062, mat = new THREE.Matrix4(), cor = new THREE.Color(), CORES = [0x2a3a42, 0x9aabb2, COR.laranja, COR.turquesa];
  const grade = p.adicionar(new THREE.InstancedMesh(new THREE.BoxGeometry(LADO * 0.82, 0.01, LADO * 0.82), new THREE.MeshBasicMaterial({ color: 0xffffff }), 1800)); grade.frustumCulled = false; grade.setColorAt(0, cor);
  const rival = p.escolha('Rede contra', Object.keys(PARES).map((n) => [n, n]), { aoMudar: mostra }), cena = p.escolha('Cena', CENAS.map((n, i) => [String(i), n]), { aoMudar: mostra });
  const quantos = p.faixa('Robôs na prova', { min: 100, max: 1800, passo: 100, valor: 1800, aoMudar: mostra });
  p.botao('Sortear outros robôs', () => { semente++; mostra(); });
  const la = p.leitura('Só um caiu'), lp = p.leitura('Valor-p'), lv = p.leitura('Veredito');
  let semente = 1;
  function mostra() {
    const c = +cena.valor, total = ROBOS[c], [a, b] = PARES[rival.valor][c], ambos = QUEDAS[c] - a, n = Math.min(total, quantos.valor);
    const lista = [...Array(ambos).fill(1), ...Array(a).fill(2), ...Array(b).fill(3), ...Array(total - ambos - a - b).fill(0)], s = sorteador(97 * semente + c);
    for (let i = lista.length - 1; i > 0; i--) { const j = Math.floor(s.uniforme() * (i + 1)); [lista[i], lista[j]] = [lista[j], lista[i]]; }
    const usados = lista.slice(0, n), linhas = Math.ceil(n / COLUNAS), sa = usados.filter((x) => x === 2).length, sb = usados.filter((x) => x === 3).length, v = sinal(sa, sb);
    grade.count = n;
    usados.forEach((tipo, i) => { grade.setMatrixAt(i, mat.makeTranslation(((i % COLUNAS) - (COLUNAS - 1) / 2) * LADO, 0, ((linhas - 1) / 2 - Math.floor(i / COLUNAS)) * LADO)); grade.setColorAt(i, cor.setHex(CORES[tipo])); });
    grade.instanceMatrix.needsUpdate = grade.instanceColor.needsUpdate = true;
    la(`rede ${sa}, ${rival.valor} ${sb}`); lp(v < 0.0001 ? 'menor que 0,0001' : br(v, 4)); lv(v >= 0.05 ? 'empate' : sa < sb ? 'a rede ganha' : 'a rede perde'); p.desenhar();
  }
  mostra();
}
export const estatica = true;
