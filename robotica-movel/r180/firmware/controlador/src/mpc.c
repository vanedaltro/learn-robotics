#include "mpc.h"

#include <math.h>

#include "busca.h"
#include "conta.h"
#include "mpc_dados.h"

enum { N = MPC_PASSOS };

void mpc_planeja(Mpc *m, const float estado[MPC_ESTADOS], const float velocidades[MPC_PASSOS]) {
    float f[N];
    bool preso[N], algum = false;
    for (int i = 0; i < N; i++)
        f[i] = produto(MPC_ESTADO + i * MPC_ESTADOS, estado, MPC_ESTADOS) - produto(MPC_PEDIDO + i * N, velocidades, N);
    for (int i = 0; i < N; i++) {
        float livre = -produto(MPC_H_INVERSA + i * N, f, N); // o melhor plano, se o motor não tivesse limite
        preso[i] = fabsf(livre) >= TORQUE_MAX;
        algum = algum || preso[i];
        m->torques[i] = limita(livre, -TORQUE_MAX, TORQUE_MAX);
    }
    m->voltas = algum ? busca_plano(MPC_H, f, m->torques, preso, TORQUE_MAX) : 0;
}

void mpc_preve(const Mpc *m, const float estado[MPC_ESTADOS], float previsto[MPC_PASSOS][MPC_ESTADOS]) {
    const float *antes = estado;
    for (int k = 0; k < N; k++) {
        for (int i = 0; i < MPC_ESTADOS; i++)
            previsto[k][i] = produto(MPC_A + i * MPC_ESTADOS, antes, MPC_ESTADOS) + MPC_B[i] * m->torques[k];
        antes = previsto[k];
    }
}
