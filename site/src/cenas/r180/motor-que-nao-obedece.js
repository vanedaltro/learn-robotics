import { br, limitar } from '../palco.js';
import { carregarR180 } from './cad.js';
import { R180, FISICA, resolver } from './modelo.js';
import { lqr } from './_lqr.js';
import { acompanhar, posar } from './_camera.js';

export const descricao = 'O R180 vai e volta entre dois lugares com o mesmo LQR. Você escolhe se o motor entrega o torque pedido ou se recebe tensão, e soma atrito seco e atraso.';
export const dica = 'Escolha "tensão, sem a conta" e veja o passeio aumentar. Depois ligue a conta do firmware. Por fim, suba o atraso devagar: ele quase não avisa antes de derrubar.';
export const opcoes = { camera: [0.42, -0.86, 0.3], alvo: [0.1, 0, 0.07], proporcao: 1.4 };

const { m, r, l, g } = FISICA, FREIO = 0.001365, PICO = 0.035, TRAVADO = 0.0843, H = 0.001, VAI = 0.2;
const K = lqr([0.1, 0.2, (3 * Math.PI) / 180, 1], 0.0125);
/** Quanto um torque nas duas rodas muda a velocidade da roda vista pelo motor. */
const torquePara = (phi) => resolver(phi, 2 / r, -2);

/** O R180 do capítulo 8.17: tensão no lugar de torque, atrito que prende e fila de comandos. */
export class R180Real extends R180 {
  constructor() { super(); this.tensao = false; this.compensa = false; this.seco = 0; this.espera = 0; }
  passo() {
    if (this.caido) return;
    const giro = this.v / r - this.w;
    if (this.k % 4 === 0) this.fila.push([this.k + this.espera, limitar(-(K[0] * (this.x - this.alvo) + K[1] * this.v + K[2] * this.phi + K[3] * this.w), -PICO, PICO)]);
    while (this.fila.length && this.fila[0][0] <= this.k) this.pedido = this.fila.shift()[1];
    this.k++;
    this.torque = limitar(this.pedido + (this.compensa ? FREIO * giro : 0), -TRAVADO, TRAVADO) - (this.tensao ? FREIO * giro : 0);
    const T = 2 * this.torque, [a, alfa] = resolver(this.phi, T / r + m * l * Math.sin(this.phi) * this.w ** 2, m * g * l * Math.sin(this.phi) - T);
    const [ea, ealfa] = torquePara(this.phi), livre = giro + H * (a / r - alfa), prende = limitar(-livre / (H * (ea / r - ealfa)), -this.seco, this.seco);
    this.v += H * (a + ea * prende); this.w += H * (alfa + ealfa * prende);
    this.x += H * this.v; this.phi += H * this.w; this.giro += (H * this.v) / r;
    if (Math.abs(this.phi) > 1.2) { this.caido = true; this.w = 0; }
  }
}

export default async function (p) {
  const { COR } = p, cad = await carregarR180(p), modelo = new R180Real(), seguir = acompanhar(p, { tamanho: 3, divisoes: 60, rapidez: 1.5 });
  const alvo = p.linha([[0, -0.14, 0.001], [0, 0.14, 0.001]], COR.laranja, 4), nota = p.rotulo('vá para cá', [0, -0.17, 0.001], COR.laranja);
  const motor = p.escolha('O motor recebe', [['torque', 'torque, como no treino'], ['tensao', 'tensão, sem a conta'], ['conta', 'tensão, com a conta']], { aoMudar: ajusta });
  const seco = p.faixa('Atrito seco', { min: 0, max: 5, passo: 0.5, valor: 0, unidade: 'mN·m', aoMudar: ajusta }), atraso = p.faixa('Atraso', { min: 0, max: 36, passo: 4, valor: 0, unidade: 'ms', aoMudar: ajusta });
  function ajusta() {
    Object.assign(modelo, { tensao: motor.valor !== 'torque', compensa: motor.valor === 'conta', seco: seco.valor / 1000, espera: atraso.valor });
    if (modelo.caido) p.recomecar();
  }
  const le = p.leitura('Longe do alvo'), lp = p.leitura('Pedido'), lc = p.leitura('Chega na roda');
  let relogio = 0;
  p.inicio(() => { modelo.zerar(0); modelo.phi = 0.03; modelo.alvo = 0; relogio = 0; ajusta(); seguir.voltar(); });
  p.fisica(H, () => {
    relogio += H;
    // O alvo desliza a 0,25 m/s, como no programa do capítulo, e fica 4 s em cada ponta.
    const meta = Math.floor(relogio / 4) % 2 ? VAI : 0;
    modelo.alvo += limitar(meta - modelo.alvo, -0.25 * H, 0.25 * H);
    modelo.passo();
  });
  p.quadro((_, dt) => {
    posar(cad, modelo); if (!modelo.caido) seguir(limitar(modelo.x, -0.6, 0.6) * 0.5, dt);
    alvo.position.x = modelo.alvo; nota.position.x = modelo.alvo;
    le(modelo.caido ? 'caiu' : `${br(1000 * Math.abs(modelo.x - modelo.alvo), 0)} mm`);
    lp(modelo.caido ? '—' : `${br(1000 * modelo.pedido, 1)} mN·m`); lc(modelo.caido ? '—' : `${br(1000 * modelo.torque, 1)} mN·m`);
  });
}
