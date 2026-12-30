#include "memoria.h"

#include <math.h>
#include <string.h>

#include "inteiros.h"
#include "memoria_dados.h"

enum { N = MEMORIA_TAMANHO };

_Static_assert(N == M_TAMANHO, "memoria_dados.h é de outra memória: rode python -m sim.export_c");

static float sigmoide(float x) { return 1 / (1 + expf(-x)); }

static void arredonda(const float *x, const float *escala, int quantos, int16_t *y) {
    for (int i = 0; i < quantos; i++) y[i] = cabe((int32_t)lrintf(x[i] * escala[i]));
}

void memoria_zera(Memoria *m) {
    memset(m->resumo, 0, sizeof m->resumo);
    m->decisao = 0;
}

// Cada porta tem uma parte que vem da entrada (nova) e outra do resumo (antiga), na ordem: esquece, mantém, proposta.
static void atualiza(Memoria *m, const float *entrada) {
    static int16_t x[M_ENTRADAS] __attribute__((aligned(4))), y[N] __attribute__((aligned(4)));
    static float sinal[N], nova[3 * N], antiga[3 * N];
    arredonda(entrada, M_ESCALA, M_ENTRADAS, x);
    camada_inteira(m->entra, M_CONTA_ENTRA, M_DESVIOS_ENTRA, x, M_ENTRADAS, sinal, N);
    for (int i = 0; i < N; i++) {
        float elu = sinal[i] > 0 ? sinal[i] : expm1f(sinal[i]);
        y[i] = cabe((int32_t)lrintf(elu * M_ESCALA_ELU));
    }
    camada_inteira(m->nova, M_CONTA_NOVA, M_DESVIOS_NOVA, y, N, nova, 3 * N);
    for (int i = 0; i < N; i++) y[i] = cabe((int32_t)lrintf(m->resumo[i] * M_ESCALA_RESUMO));
    camada_inteira(m->antiga, M_CONTA_ANTIGA, M_DESVIOS_ANTIGA, y, N, antiga, 3 * N);
    for (int i = 0; i < N; i++) {
        float esquece = sigmoide(nova[i] + antiga[i]), mantem = sigmoide(nova[N + i] + antiga[N + i]);
        float proposta = tanhf(nova[2 * N + i] + esquece * antiga[2 * N + i]);
        m->resumo[i] = (1 - mantem) * proposta + mantem * m->resumo[i];
    }
}

void memoria_anda(Memoria *m, const float *entrada) {
    if (m->decisao == 0) atualiza(m, entrada);
    m->decisao = (m->decisao + 1) % M_CADA;
}
