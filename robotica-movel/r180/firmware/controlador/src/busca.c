#include "busca.h"

#include <math.h>

#include "conta.h"

enum { N = MPC_PASSOS };

// Uma decisão não pode demorar mais que o previsto. O plano já respeita os limites em qualquer volta, então parar antes
// do fim só o deixa um pouco pior.
enum { VOLTAS_MAX = 25 };

static const float PARADO = 1e-6f; // N·m: o plano não muda mais
static const float EMPURRA = 1;     // força contra o limite que ainda é arredondamento: vale menos de 1e-5 N·m

// Resolve M x = b, com M simétrica e positiva, por Cholesky. M vira o fator, e b vira a resposta.
static void resolve(float M[N][N], float b[N], int n) {
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < i; j++) M[i][j] = (M[i][j] - produto(M[i], M[j], j)) / M[j][j];
        M[i][i] = sqrtf(M[i][i] - produto(M[i], M[i], i));
        b[i] = (b[i] - produto(M[i], b, i)) / M[i][i];
    }
    for (int i = n - 1; i >= 0; i--) {
        for (int j = i + 1; j < n; j++) b[i] -= M[j][i] * b[j];
        b[i] /= M[i][i];
    }
}

// Quanto mudar os torques soltos para chegar ao melhor plano, com os presos parados no limite.
static void direcao(const float H[N * N], const float inclina[N], const bool preso[N], float muda[N]) {
    static float M[N][N];
    float b[N];
    int soltos[N], n = 0;
    for (int i = 0; i < N; i++) {
        muda[i] = 0;
        if (!preso[i]) soltos[n++] = i;
    }
    for (int i = 0; i < n; i++) {
        for (int j = 0; j <= i; j++) M[i][j] = H[soltos[i] * N + soltos[j]];
        b[i] = -inclina[soltos[i]];
    }
    resolve(M, b, n);
    for (int i = 0; i < n; i++) muda[soltos[i]] = b[i];
}

// Anda na direção até o primeiro torque bater no limite, que fica preso.
static void anda(float u[N], const float muda[N], bool preso[N], float limite) {
    float parte = 1;
    int bateu = -1;
    for (int i = 0; i < N; i++) {
        if (muda[i] == 0) continue;
        float cabe = (copysignf(limite, muda[i]) - u[i]) / muda[i];
        if (cabe < parte) {
            parte = cabe;
            bateu = i;
        }
    }
    for (int i = 0; i < N; i++) u[i] = limita(u[i] + parte * muda[i], -limite, limite);
    if (bateu < 0) return;
    u[bateu] = copysignf(limite, muda[bateu]);
    preso[bateu] = true;
}

// Solta o torque que mais ganharia saindo do limite. Falso se nenhum ganha: o plano é o melhor.
static bool solta(const float u[N], const float inclina[N], bool preso[N]) {
    float maior = EMPURRA;
    int qual = -1;
    for (int i = 0; i < N; i++) {
        float ganho = copysignf(1, u[i]) * inclina[i];
        if (!preso[i] || ganho < maior) continue;
        maior = ganho;
        qual = i;
    }
    if (qual >= 0) preso[qual] = false;
    return qual >= 0;
}

static bool quieto(const float muda[N]) {
    for (int i = 0; i < N; i++)
        if (fabsf(muda[i]) > PARADO) return false;
    return true;
}

// Método do conjunto ativo: guarda quais torques estão no limite e melhora os outros. Cada volta prende ou solta um.
int busca_plano(const float H[N * N], const float f[N], float u[N], bool preso[N], float limite) {
    float inclina[N], muda[N];
    for (int volta = 1; volta <= VOLTAS_MAX; volta++) {
        for (int i = 0; i < N; i++) inclina[i] = produto(H + i * N, u, N) + f[i];
        direcao(H, inclina, preso, muda);
        if (!quieto(muda))
            anda(u, muda, preso, limite);
        else if (!solta(u, inclina, preso))
            return volta;
    }
    return VOLTAS_MAX;
}
