// A memória da rede: 64 números que resumem tudo o que o robô sentiu desde o começo do ensaio.
//
// É uma GRU. A cada 32 ms ela mistura o resumo antigo com o que os sensores dizem agora, e assim percebe o que não muda
// durante o ensaio e nenhum sensor mede: atraso, atrito e força do motor.
#pragma once

#include <stdint.h>

#define MEMORIA_TAMANHO 64

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const uint8_t *entra, *nova, *antiga; // pesos com +128, como os da rede. Precisam estar na RAM
    float resumo[MEMORIA_TAMANHO];        // de -1 a 1
    int decisao;                          // quantas já passaram desde a última atualização
} Memoria;

// Esquece tudo. Não mexe nos pesos.
void memoria_zera(Memoria *m);
// Chame uma vez por decisão de 8 ms, com as 296 entradas do controlador. Só uma em cada quatro faz a conta.
void memoria_anda(Memoria *m, const float *entrada);

#ifdef __cplusplus
}
#endif
