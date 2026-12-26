// Contas pequenas que mais de um arquivo usa.
#pragma once

static inline float limita(float x, float menor, float maior) { return x < menor ? menor : x > maior ? maior : x; }

static inline float produto(const float *a, const float *b, int quantos) {
    float soma = 0;
    for (int i = 0; i < quantos; i++) soma += a[i] * b[i];
    return soma;
}
