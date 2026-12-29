// Contas com pesos de 8 bits e sinais de 16, que a rede e a memória usam.
#pragma once

#include <math.h>
#include <stdint.h>

#ifdef __XTENSA__
#include <xtensa/config/core-isa.h>
#endif

static inline int16_t cabe(int32_t x) { return x > 32767 ? 32767 : x < -32768 ? -32768 : (int16_t)x; }

// Soma de pesos[j] · x[j], com quantos múltiplo de 4 e os dois alinhados em 4 bytes. Os pesos são lidos de quatro em
// quatro, porque a memória de instruções do ESP32, onde ficam os da memória da rede, não entrega um byte sozinho.
static inline int32_t soma_inteira(const uint8_t *pesos, const int16_t *x, int quantos) {
#if defined(XCHAL_HAVE_MAC16) && XCHAL_HAVE_MAC16
    // MAC16: multiplica e soma em uma instrução. Cada leitura fica longe do uso, para o processador não esperar.
    int32_t total, quatro, a, b, par, zero = 0, voltas = quantos / 4;
    __asm__ volatile(
        "wsr.acclo %[zero]\n"
        "wsr.acchi %[zero]\n"
        "loopnez %[voltas], 1f\n"
        "l32i %[quatro], %[p], 0\n"
        "l32i %[par], %[x], 0\n"
        "extui %[a], %[quatro], 0, 8\n"
        "extui %[b], %[quatro], 8, 8\n"
        "mula.aa.ll %[a], %[par]\n"
        "mula.aa.lh %[b], %[par]\n"
        "l32i %[par], %[x], 4\n"
        "extui %[a], %[quatro], 16, 8\n"
        "extui %[b], %[quatro], 24, 8\n"
        "mula.aa.ll %[a], %[par]\n"
        "addi %[p], %[p], 4\n"
        "addi %[x], %[x], 8\n"
        "mula.aa.lh %[b], %[par]\n"
        "1:\n"
        "rsr.acclo %[total]\n"
        : [total] "=r"(total), [quatro] "=&r"(quatro), [a] "=&r"(a), [b] "=&r"(b), [par] "=&r"(par), [p] "+r"(pesos),
          [x] "+r"(x)
        : [zero] "r"(zero), [voltas] "r"(voltas)
        : "memory");
    return total;
#else
    uint32_t total = 0;
    for (int j = 0; j < quantos; j++) total += (uint32_t)(pesos[j] * x[j]);
    return (int32_t)total;
#endif
}

// y = pesos · x + desvios. A soma é em inteiros e só o resultado vira ponto flutuante. conta é o valor de uma unidade da
// soma de cada saída. Com o +128 dos pesos a soma pode dar a volta em 32 bits, mas sem sinal a volta se cancela quando
// os 128 saem. O que resta cabe: 360 parcelas de no máximo 2^7 · 2^15.
static inline void camada_inteira(const uint8_t *pesos, const float *conta, const float *desvios, const int16_t *x,
                                  int entradas, float *y, int saidas) {
    uint32_t sobra = 0;
    for (int j = 0; j < entradas; j++) sobra += (uint32_t)(128 * x[j]);
    for (int i = 0; i < saidas; i++, pesos += entradas) {
        int32_t total = (int32_t)((uint32_t)soma_inteira(pesos, x, entradas) - sobra);
        y[i] = (float)total * conta[i] + desvios[i];
    }
}
