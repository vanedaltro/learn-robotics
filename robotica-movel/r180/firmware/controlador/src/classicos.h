// Os controladores clássicos das provas: LQR, PID, MPC e NMPC. Decidem a cada 4 ms e devolvem as mesmas quatro ações da rede.
//
// Eles só diferem no torque comum. O rumo é um PD, e as pernas vão direto para o comprimento pedido.
#pragma once

#include "controle.h"
#include "mpc.h"
#include "nmpc.h"

typedef struct {
    float soma;     // LQR, MPC e NMPC: erro acumulado para a frente, em m·s
    float integral; // PID: inclinação que o laço de velocidade acumulou
    float alvo;     // PID: inclinação pedida, contada do equilíbrio
    float giro;     // PID: giro filtrado
    int contagem;   // PID, MPC e NMPC: períodos até o laço de velocidade andar, ou o plano mudar, de novo
    Mpc mpc;
    Nmpc nmpc;
    // Só para mostrar a conta por dentro, no painel
    float estado[4];     // posição, velocidade, inclinação e giro, em relação ao pedido
    float parcelas[5];   // N·m. LQR: uma para cada estado e a da soma. PID: a da inclinação e a do giro. MPCs: a do
                         // plano e a da soma
    float quer, proporcional; // PID, laço de fora: velocidade pedida e a parte proporcional da inclinação
    float velocidades[MPC_PASSOS]; // MPCs: o pedido em cada passo do plano
} Classicos;

void classicos_zera(Classicos *k);
void classicos_lqr(Classicos *k, const Controle *c, float acao[CONTROLE_ACOES]);
void classicos_pid(Classicos *k, const Controle *c, float acao[CONTROLE_ACOES]);
void classicos_mpc(Classicos *k, const Controle *c, float acao[CONTROLE_ACOES]);
void classicos_nmpc(Classicos *k, const Controle *c, float acao[CONTROLE_ACOES]);
