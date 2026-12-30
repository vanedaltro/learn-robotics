import { br, limitar } from '../palco.js';
import { sorteador } from '../estimacao/_comum.js';
import { lembrar } from './_memoria.js';

export const descricao = 'Um carrinho recebe comandos ao acaso, e ninguém diz qual é a força do motor dele. A memória de 16 números chega ao valor certo e fica. A conta que só usa os últimos 0,4 s pula sem parar.';
export const dica = 'As 16 barras são tudo o que a rede guarda. Elas balançam com o comando, e o palpite turquesa quase não. Troque o motor no meio e conte quanto ela demora para acreditar.';
export const opcoes = { plano: true, altura: 3.1, alvo: [0, 0, 0.1], proporcao: 1.3 };

const H = 0.02, RUIDO = 0.02, JANELA = 20, TEMPO = 8, N = 16;

export default function (p) {
  const { COR } = p, X = (t) => -1.75 + (3.5 * t) / TEMPO, Z = (k) => -1.2 + 0.55 * k; // k de 0 a 2,4
  p.linha([[X(0), 0, Z(0)], [X(TEMPO), 0, Z(0)]], COR.apagado, 2); for (const k of [0, 1, 2]) p.rotulo(String(k), [X(0) - 0.1, 0, Z(k)]);
  for (const t of [2, 4, 6, 8]) p.rotulo(`${t} s`, [X(t), 0, Z(0) - 0.12]);
  p.rotulo('força do motor, k', [X(0) + 0.42, 0, Z(2.5)]);
  const certa = p.linha([], COR.claro, 2), curta = p.linha([], COR.laranja, 2), longa = p.linha([], COR.turquesa, 4);
  const barras = Array.from({ length: N }, (_, i) => { const b = p.caixote(0.14, 0.05, 1, COR.turquesa); b.position.x = -1.6 + (3.2 * i) / (N - 1); return b; });
  p.linha([[-1.75, 0, 0.72], [1.75, 0, 0.72]], COR.apagado, 1); p.rotulo('os 16 números da memória', [0, 0, 1.22]);
  const pista = p.linha([[-1.75, 0, 1.38], [1.75, 0, 1.38]], COR.apagado, 2), carro = p.caixote(0.24, 0.05, 0.1, COR.claro), forca = p.seta([0, -0.1, 0], [0.1, -0.1, 0], COR.laranja, 0.014);
  pista.position.y = 0.1;

  const k = p.faixa('Motor do carrinho, k', { min: 0.5, max: 2, passo: 0.1, valor: 1.6 });
  p.botao('Trocar o motor sem avisar', () => { k.definir(k.valor > 1.1 ? 0.6 : 1.8); }, { destaque: true });
  const lm = p.leitura('Memória diz'), lj = p.leitura('Últimos 0,4 s dizem'), lk = p.leitura('Verdade');
  let s, h, e, semente = 0;
  const zera = () => { e.t = 0; e.certa = []; e.curta = []; e.longa = []; };
  p.inicio(() => {
    s = sorteador(20 + semente++); h = new Array(N).fill(0);
    e = { v: 0, x: 0, medida: RUIDO * s.normal(), a: 2 * s.normal(), b: 2 * s.normal(), n: 0, passado: [], kj: 1, km: 1, u: 0 }; zera();
  });
  p.fisica(H, () => {
    const parte = e.n % 10; if (parte === 0 && e.n) { e.a = e.b; e.b = 2 * s.normal(); }
    e.u = e.a + ((e.b - e.a) * parte) / 10; e.n++;
    e.v += k.valor * e.u * H; e.x += e.v * H;
    const medida = e.v + RUIDO * s.normal(), dv = medida - e.medida; e.medida = medida;
    e.km = lembrar(h, e.u, dv);
    e.passado.push([e.u * H, dv]); if (e.passado.length > JANELA) e.passado.shift();
    // Mínimos quadrados na janela: a melhor reta de dv contra u·h.
    e.kj = limitar(e.passado.reduce((q, [a, b]) => q + a * b, 0) / Math.max(1e-6, e.passado.reduce((q, [a]) => q + a * a, 0)), 0, 2.4);
    e.t += H; if (e.t > TEMPO) zera();
    e.certa.push([X(e.t), 0.02, Z(k.valor)]); e.curta.push([X(e.t), 0.01, Z(e.kj)]); e.longa.push([X(e.t), 0, Z(limitar(e.km, 0, 2.4))]);
  });
  p.quadro(() => {
    certa.pontos(e.certa); curta.pontos(e.curta); longa.pontos(e.longa);
    barras.forEach((b, i) => { b.scale.z = Math.max(0.005, Math.abs(h[i]) * 0.38); b.position.z = 0.72 + h[i] * 0.19; });
    const x = ((((e.x * 0.5 + 1.6) % 3.2) + 3.2) % 3.2) - 1.6; carro.position.set(x, 0, 1.44);
    const lado = 0.13 * Math.sign(e.u); forca.mover([x + lado, 0, 1.44], [x + lado + 0.1 * e.u, 0, 1.44]);
    lm(br(e.km, 2)); lj(br(e.kj, 2)); lk(br(k.valor, 1));
  });
}
