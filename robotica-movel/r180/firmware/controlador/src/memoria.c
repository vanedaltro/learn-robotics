#include "memoria.h"

#include <math.h>
#include <string.h>

#include "inteiros.h"
#include "memoria_dados.h"

enum { N = MEMORIA_TAMANHO };

_Static_assert(N == M_TAMANHO, "memoria_dados.h é de outra memória: rode python -m sim.export_c");
_Static_assert(M_ENTRADAS == MEMORIA_ENTRADAS && M_CADA == 4, "a conta está dividida em quatro decisões");

static float sigmoide(float x) { return 1 / (1 + expf(-x)); }

static void arredonda(const float *x, const float *escala, int quantos, int16_t *y) {
    for (int i = 0; i < quantos; i++) y[i] = cabe((int32_t)lrintf(x[i] * escala[i]));
}

// As quatro partes da conta têm mais ou menos o mesmo tamanho. Cada porta tem uma parcela que vem da entrada (nova) e
// outra do resumo (antiga), na ordem: esquece, mantém, proposta. A antiga não depende da leitura: fica pronta antes dela.
static void olha(Memoria *m, int inicio, int fim) {
    float sinal[N];
    camada_inteira(m->entra + inicio * M_ENTRADAS, M_CONTA_ENTRA + inicio, M_DESVIOS_ENTRA + inicio, m->foto,
                   M_ENTRADAS, sinal, fim - inicio);
    for (int i = inicio; i < fim; i++) {
        float x = sinal[i - inicio], elu = x > 0 ? x : expm1f(x);
        m->visto[i] = cabe((int32_t)lrintf(elu * M_ESCALA_ELU));
    }
}

static void mistura(Memoria *m) {
    static float nova[3 * N];
    camada_inteira(m->nova, M_CONTA_NOVA, M_DESVIOS_NOVA, m->visto, N, nova, 3 * N);
    for (int i = 0; i < N; i++) {
        float esquece = sigmoide(nova[i] + m->parcela[i]), mantem = sigmoide(nova[N + i] + m->parcela[N + i]);
        float proposta = tanhf(nova[2 * N + i] + esquece * m->parcela[2 * N + i]);
        m->resumo[i] = (1 - mantem) * proposta + mantem * m->resumo[i];
    }
}

static void prepara(Memoria *m) {
    static int16_t y[N] __attribute__((aligned(4)));
    for (int i = 0; i < N; i++) y[i] = cabe((int32_t)lrintf(m->resumo[i] * M_ESCALA_RESUMO));
    camada_inteira(m->antiga, M_CONTA_ANTIGA, M_DESVIOS_ANTIGA, y, N, m->parcela, 3 * N);
}

void memoria_zera(Memoria *m) {
    memset(m->resumo, 0, sizeof m->resumo);
    m->decisao = 0;
}

// Ninguém espera pela primeira decisão do ensaio, e a rede nunca treinou com o resumo vazio.
static void nasce(Memoria *m, const float *entrada) {
    arredonda(entrada, M_ESCALA, M_ENTRADAS, m->foto);
    prepara(m);
    olha(m, 0, N);
    mistura(m);
}

void memoria_anda(Memoria *m, const float *entrada) {
    int vez = m->decisao++;
    if (vez == 0) nasce(m, entrada);
    if (vez < M_CADA - 1) return; // a primeira conta já saiu inteira
    switch (vez % M_CADA) {
    case 0:
        arredonda(entrada, M_ESCALA, M_ENTRADAS, m->foto);
        olha(m, 0, N / 2);
        break;
    case 1: olha(m, N / 2, N); break;
    case 2: mistura(m); break;
    case 3: prepara(m); break;
    }
}
