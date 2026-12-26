// MPC linear: escolhe os 15 torques dos próximos 120 ms que melhor seguem o pedido, sem passar do limite do motor.
// Só o primeiro é usado. 8 ms depois, tudo é planejado de novo com uma leitura nova.
//
// O robô é um modelo linear: estado seguinte = A · estado + B · torque, a cada 8 ms. Com ele, o custo do plano vira
//
//     ½ uᵀ H u + fᵀ u,  com cada |u| até TORQUE_MAX
//
// H não muda e vem pronta de sim/export_c.py. Só f depende do estado e do pedido.
#pragma once

#define MPC_PASSOS 15
#define MPC_ESTADOS 4 // posição, velocidade, inclinação e giro

typedef struct {
    float torques[MPC_PASSOS]; // o plano, em N·m por roda
    int voltas;                // quantas a busca precisou. Zero: nenhum torque chegou ao limite
} Mpc;

// velocidades são as pedidas ao fim de cada passo. A posição do estado conta a partir do ponto pedido agora.
void mpc_planeja(Mpc *m, const float estado[MPC_ESTADOS], const float velocidades[MPC_PASSOS]);
// Onde o modelo acha que o robô estará ao fim de cada passo. Só para mostrar no painel: a placa não chama.
void mpc_preve(const Mpc *m, const float estado[MPC_ESTADOS], float previsto[MPC_PASSOS][MPC_ESTADOS]);
