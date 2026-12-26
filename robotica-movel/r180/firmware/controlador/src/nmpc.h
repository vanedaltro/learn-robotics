// MPC não linear: planeja os 15 torques dos próximos 120 ms com o seno e o cosseno do pêndulo, em vez de uma reta.
//
// Faz três coisas que o MPC linear (mpc.h) não faz:
//   1. adianta o estado até o instante em que o torque decidido agora chega às rodas
//   2. estima a força que falta no modelo, como a da rampa, e já planeja contando com ela
//   3. refaz a reta em volta do plano anterior a cada decisão, em vez de usar sempre a do robô em pé
//
// Ordem de uso, a cada 4 ms: nmpc_observa, nmpc_planeja (só a cada 8 ms) e nmpc_enviou.
#pragma once

#include <stdbool.h>

#include "mpc.h"

#define NMPC_ATRASO_MAX 8 // períodos de 4 ms

typedef struct {
    float torques[MPC_PASSOS];                     // o plano, em N·m por roda
    float forca, momento;                          // o que falta no modelo: N para a frente e N·m no corpo
    float antes[MPC_ESTADOS];                      // o estado do período anterior
    float enviados[NMPC_ATRASO_MAX + 1];           // os últimos torques, do mais velho ao mais novo
    bool iniciado;
    int voltas;                                    // quantas a busca precisou
} Nmpc;

void nmpc_zera(Nmpc *m);
void nmpc_observa(Nmpc *m, const float estado[MPC_ESTADOS]);
// velocidade é a pedida agora, e velocidades, as pedidas ao fim de cada passo.
void nmpc_planeja(Nmpc *m, const float estado[MPC_ESTADOS], float velocidade, const float velocidades[MPC_PASSOS]);
void nmpc_enviou(Nmpc *m, float torque);
// Onde o modelo acha que o robô estará ao fim de cada passo. Só para mostrar no painel: a placa não chama.
void nmpc_preve(const Nmpc *m, const float estado[MPC_ESTADOS], float previsto[MPC_PASSOS][MPC_ESTADOS]);
