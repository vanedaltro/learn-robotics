#include "rede.h"

#include <math.h>

#include "inteiros.h"
#include "rede_dados.h"

_Static_assert(ENTRADAS == REDE_ENTRADAS, "rede_dados.h é de outra rede: rode python -m sim.export_c");

// Troca o passo de 2^de para 2^para, arredondando.
static int32_t troca(int32_t x, int de, int para) {
    int casas = para - de;
    if (casas <= 0) return x * (1 << -casas);
    return (x + (1 << (casas - 1))) >> casas;
}

// A curva dos negativos vem da tabela, com uma reta entre dois pontos.
static int16_t elu(int32_t x, int de, int para) {
    if (x >= 0) return cabe(troca(x, de, para));
    int casas = -de - 5;  // 1/32 em passos de x
    int32_t longe = x + (16 << -de);
    if (longe <= 0) return (int16_t)troca(ELU[0], -15, para);
    int32_t i = longe >> casas, resto = longe & ((1 << casas) - 1);
    return (int16_t)troca(ELU[i] + (((ELU[i + 1] - ELU[i]) * resto) >> casas), -15, para);
}

static void camada(const uint8_t *pesos, const float *conta, const float *desvios, const int16_t *x, int entradas,
                   int soma, int saida, int16_t *y) {
    static float somas[OCULTA];
    camada_inteira(pesos, conta, desvios, x, entradas, somas, OCULTA);
    for (int i = 0; i < OCULTA; i++) y[i] = elu(cabe((int32_t)lrintf(somas[i])), soma, saida);
}

static float limita(float x, float topo) { return x > topo ? topo : x < -topo ? -topo : x; }

static int16_t oculta1[OCULTA] __attribute__((aligned(4))), oculta2[OCULTA];

void rede_neuronios(int camada, float *saida) {
    for (int i = 0; i < OCULTA; i++) saida[i] = ldexpf(camada ? oculta2[i] : oculta1[i], camada ? ELU2_PASSO : ELU1_PASSO);
}

void rede_inteira(const Rede *rede, const float *entrada, float *acao) {
    static int16_t x[ENTRADAS] __attribute__((aligned(4)));
    for (int i = 0; i < ENTRADAS; i++) x[i] = cabe((int32_t)lrintf(entrada[i] * ESCALA[i]));
    camada(rede->pesos1, CONTA1, DESVIOS1, x, ENTRADAS, SOMA1_PASSO, ELU1_PASSO, oculta1);
    camada(rede->pesos2, CONTA2, DESVIOS2, oculta1, OCULTA, SOMA2_PASSO, ELU2_PASSO, oculta2);
    for (int i = 0; i < ACOES; i++) {
        int64_t total = DESVIOS3[i];
        for (int j = 0; j < OCULTA; j++) total += (int32_t)PESOS3[i * OCULTA + j] * oculta2[j];
        acao[i] = limita(ldexpf((float)total, CONTA3_PASSO), i == 0 ? ACAO_PICO : 1);
    }
}
