// A memória da rede: 64 números que resumem tudo o que o robô sentiu desde o começo do ensaio.
//
// É uma GRU. A cada 32 ms ela mistura o resumo antigo com o que os sensores dizem agora, e assim percebe o que não muda
// durante o ensaio e nenhum sensor mede: atraso, atrito e força do motor.
//
// A conta é dividida entre quatro decisões, para nenhuma demorar mais que as outras. Por isso o resumo novo aparece duas
// decisões, ou 16 ms, depois da leitura que o gerou.
#pragma once

#include <stdint.h>

#define MEMORIA_ENTRADAS 296
#define MEMORIA_TAMANHO 64

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const uint8_t *entra, *nova, *antiga; // pesos com +128, como os da rede. Precisam estar na RAM
    float resumo[MEMORIA_TAMANHO];        // de -1 a 1
    int decisao;                          // quantas já passaram no ensaio: diz qual das quatro partes vem agora
    // O que uma parte deixa para a seguinte
    int16_t foto[MEMORIA_ENTRADAS] __attribute__((aligned(4))); // as entradas da decisão que abriu a volta
    int16_t visto[MEMORIA_TAMANHO] __attribute__((aligned(4))); // depois da primeira camada
    float parcela[3 * MEMORIA_TAMANHO];                         // das três portas, a parte que vem do resumo
} Memoria;

// Esquece tudo. Não mexe nos pesos.
void memoria_zera(Memoria *m);
// Chame uma vez por decisão de 8 ms, com as 296 entradas do controlador. Cada uma faz um quarto da conta; a primeira do ensaio, tudo.
void memoria_anda(Memoria *m, const float *entrada);

#ifdef __cplusplus
}
#endif
