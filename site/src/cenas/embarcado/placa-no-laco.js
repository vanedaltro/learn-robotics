import { br, limitar } from '../palco.js';
import { carregarR180 } from '../r180/cad.js';
import { R180 } from '../r180/modelo.js';
import { lqr } from '../r180/_lqr.js';
import { montarPlaca } from './_placa.js';
import { posar } from '../r180/_camera.js';

export const descricao = 'À esquerda, o robô simulado. À direita, a placa que decide o torque. As bolinhas são as mensagens, em câmera lenta: laranja leva os sensores, turquesa traz o torque e vermelha chegou estragada.';
export const dica = 'Comece com o simulador que espera e ponha 30 ms de demora: o robô nem percebe, só fica lento. Agora passe para tempo real, com a mesma demora.';
export const opcoes = { camera: [0.2, -0.66, 0.2], alvo: [0.15, 0, 0.085], proporcao: 1.5 };

const DECIDE = 8, LENTO = 0.02; // decisões a cada 8 ms; 1 ms do robô dura 20 ms na tela
const K = lqr([0.1, 0.2, (3 * Math.PI) / 180, 1], 0.0125), PLACA = [0.34, 0, 0.1];

/** O laço inteiro, 1 ms de relógio de parede por passo(). O mundo pode parar para esperar a placa, ou não. */
export class Laco {
  constructor(acaso = Math.random) { this.acaso = acaso; this.robo = new R180(); this.espera = true; this.demora = 6; this.estraga = 0; this.zerar(); }
  zerar() { this.robo.zerar(0); this.robo.phi = 0.07; this.torque = 0; this.robo.lei = () => this.torque; this.mundo = 0; this.parede = 0; this.correio = []; this.perdidas = 0; this.falta = false; this.pedido = -1; }
  manda() {
    const r = this.robo; this.pedido = this.parede;
    this.correio.push({ volta: false, sai: this.parede, chega: this.parede + this.demora / 2, ruim: this.acaso() < this.estraga, torque: limitar(-(K[0] * r.x + K[1] * r.v + K[2] * r.phi + K[3] * r.w), -0.035, 0.035) });
  }
  entrega() {
    for (const m of [...this.correio]) {
      if (m.chega > this.parede) continue;
      this.correio.splice(this.correio.indexOf(m), 1);
      if (m.ruim) { this.perdidas++; continue; } // o CRC não fecha: joga fora
      if (m.volta) { this.torque = m.torque; this.falta = false; } else {
        this.correio.push({ volta: true, sai: this.parede, chega: this.parede + this.demora / 2, ruim: this.acaso() < this.estraga, torque: m.torque });
        if (this.demora === 0) this.entrega();
      }
    }
  }
  passo() {
    if (this.robo.caido) return;
    this.entrega();
    if (this.mundo % DECIDE === 0 && !this.falta && this.decidido !== this.mundo) { this.decidido = this.mundo; this.falta = true; this.manda(); this.entrega(); }
    if (this.espera && this.falta) {
      if (this.parede - this.pedido > this.demora + 4) this.manda(); // ninguém respondeu: manda de novo, igual
      this.parede++; return;
    }
    this.falta = false; this.robo.passo(); this.mundo++; this.parede++;
  }
}

export default async function (p) {
  const { COR } = p, cad = await carregarR180(p), laco = new Laco();
  p.piso(1.6, 32);
  const placa = montarPlaca(p, { c: 55, l: 28, fileira: 15 }).grupo; placa.scale.setScalar(0.016); placa.rotation.x = 1.2; placa.position.set(...PLACA);
  p.rotulo('placa', [PLACA[0], 0, PLACA[2] + 0.045]); const cabo = p.linha([], COR.apagado, 2);
  const bolas = Array.from({ length: 24 }, () => { const b = p.bola(0.009, COR.laranja); b.visible = false; return b; });
  const modo = p.escolha('Simulador', [['espera', 'espera a placa'], ['corre', 'em tempo real']], { aoMudar: ajusta }), demora = p.faixa('Ida e volta', { min: 0, max: 40, passo: 2, valor: 6, unidade: 'ms', aoMudar: ajusta }), estraga = p.faixa('Mensagens estragadas', { min: 0, max: 50, passo: 5, valor: 0, unidade: '%', aoMudar: ajusta });
  p.botao('Empurrar o robô', () => { laco.robo.w += 0.8; }, { destaque: true });
  function ajusta() { Object.assign(laco, { espera: modo.valor === 'espera', demora: demora.valor, estraga: estraga.valor / 100 }); if (laco.robo.caido) p.recomecar(); }
  const li = p.leitura('Robô'), lm = p.leitura('Mundo simulado'), lr = p.leitura('Relógio de parede'), lp = p.leitura('Jogadas fora');
  p.inicio(() => { laco.decidido = -1; laco.zerar(); ajusta(); });
  p.fisica(LENTO, () => laco.passo());
  p.quadro(() => {
    const r = laco.robo, de = [r.x + 0.045, 0, 0.12]; posar(cad, r); cabo.pontos([de, [PLACA[0] - 0.045, 0, PLACA[2]]]);
    bolas.forEach((b, i) => {
      const m = laco.correio[i]; b.visible = !!m && !r.caido; if (!b.visible) return;
      const f = limitar((laco.parede - m.sai) / Math.max(1, m.chega - m.sai), 0, 1), s = m.volta ? 1 - f : f;
      b.position.set(de[0] + s * (PLACA[0] - 0.045 - de[0]), 0, de[2] + s * (PLACA[2] - de[2]) + (m.volta ? -1 : 1) * 0.045 * Math.sin(Math.PI * s) + (m.volta ? -0.008 : 0.008));
      b.material.color.setHex(m.ruim && f > 0.4 ? COR.vermelho : m.volta ? COR.turquesa : COR.laranja);
    });
    li(r.caido ? 'caiu' : `${br((r.phi * 180) / Math.PI, 1)}°`); lm(`${br(laco.mundo, 0)} ms`); lr(`${br(laco.parede, 0)} ms`); lp(br(laco.perdidas, 0));
  });
}
