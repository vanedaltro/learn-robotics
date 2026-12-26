#include "nmpc.h"

#include <math.h>
#include <string.h>

#include "busca.h"
#include "conta.h"
#include "nmpc_dados.h"

enum { N = MPC_PASSOS, E = MPC_ESTADOS };
enum { POSICAO, VELOCIDADE, INCLINACAO, GIRO };

// Quanto cada estado muda por segundo, e quanto isso muda com o estado (J) e com o torque (G).
typedef struct {
    float muda[E];
    float J[E][E], G[E];
} Derivada;

// O robô depois de um passo, e o quanto ele muda com o estado (A) e com o torque (B) de antes.
typedef struct {
    float A[E][E], B[E];
} Reta;

// Pêndulo sobre rodas. Com M = [NL_MASSA, c; c, NL_INERCIA] e c = NL_ML cos(inclinação):
//
//     M · [aceleração, aceleração angular] = [f1, f2]
//
// f1 empurra o robô para a frente, e f2 gira o corpo. O motor faz um e o contrário do outro.
static void dinamica(const Nmpc *m, const float x[E], float torque, Derivada *d) {
    float c = NL_ML * cosf(x[INCLINACAO]), s = NL_ML * sinf(x[INCLINACAO]), w = x[GIRO];
    float motor = 2 * (torque - NL_ATRITO * (x[VELOCIDADE] / NL_RAIO - w));
    float f1 = motor / NL_RAIO + s * w * w + m->forca;
    float f2 = NL_GRAVIDADE * s - motor + m->momento;
    float det = NL_MASSA * NL_INERCIA - c * c;
    float frente = (NL_INERCIA * f1 - c * f2) / det, gira = (NL_MASSA * f2 - c * f1) / det;
    memcpy(d->muda, (float[]){x[VELOCIDADE], frente, w, gira}, sizeof d->muda);

    // Uma linha por causa: como f1 e f2 mudam com a velocidade, a inclinação, o giro e o torque
    const float freio = 2 * NL_ATRITO;
    const float df1[] = {-freio / (NL_RAIO * NL_RAIO), c * w * w, freio / NL_RAIO + 2 * s * w, 2 / NL_RAIO};
    const float df2[] = {freio / NL_RAIO, NL_GRAVIDADE * c, -freio, -2};
    memset(d->J, 0, sizeof d->J);
    d->J[POSICAO][VELOCIDADE] = d->J[INCLINACAO][GIRO] = 1;
    for (int i = 0; i < 4; i++) {
        float a = (NL_INERCIA * df1[i] - c * df2[i]) / det, b = (NL_MASSA * df2[i] - c * df1[i]) / det;
        if (i == 1) { // só a inclinação muda c, e com ele a matriz M
            a += (s * f2 - 2 * c * s * frente) / det;
            b += (s * f1 - 2 * c * s * gira) / det;
        }
        if (i == 3) {
            d->G[VELOCIDADE] = a;
            d->G[GIRO] = b;
        } else {
            d->J[VELOCIDADE][i + 1] = a;
            d->J[GIRO][i + 1] = b;
        }
    }
    d->G[POSICAO] = d->G[INCLINACAO] = 0;
}

// Anda h segundos com a inclinação medida no meio do passo. reta pode ser NULL.
static void anda(const Nmpc *m, float x[E], float torque, float h, Reta *reta) {
    Derivada inicio, meio;
    float metade[E];
    dinamica(m, x, torque, &inicio);
    for (int i = 0; i < E; i++) metade[i] = x[i] + h / 2 * inicio.muda[i];
    dinamica(m, metade, torque, &meio);
    for (int i = 0; i < E; i++) x[i] += h * meio.muda[i];
    if (!reta) return;
    // Regra da cadeia: o meio do passo também muda com o começo
    for (int i = 0; i < E; i++) {
        reta->B[i] = h * (meio.G[i] + h / 2 * produto(meio.J[i], inicio.G, E));
        for (int j = 0; j < E; j++) {
            float volta = meio.J[i][j];
            for (int k = 0; k < E; k++) volta += h / 2 * meio.J[i][k] * inicio.J[k][j];
            reta->A[i][j] = (i == j) + h * volta;
        }
    }
}

// Quanto custa estar fora do pedido no passo k. O último conta também o que vem depois do plano.
static void pesa(int k, const float x[E], float custo[E]) {
    for (int i = 0; i < E; i++) custo[i] = k == N - 1 ? produto(NL_FIM + i * E, x, E) : NL_PESOS[i] * x[i];
}

// Traz para o passo k o custo do que acontece depois dele.
static void volta_um(const Reta *seguinte, float conta[E]) {
    float antes[E] = {0};
    for (int i = 0; i < E; i++)
        for (int j = 0; j < E; j++) antes[j] += seguinte->A[i][j] * conta[i];
    memcpy(conta, antes, sizeof antes);
}

// f: quanto o custo muda com cada torque, vindo do fim para o começo.
static void inclinacao_do_custo(const Reta reta[N], const float erro[N][E], float f[N]) {
    float conta[E] = {0}, custo[E];
    for (int k = N - 1; k >= 0; k--) {
        if (k < N - 1) volta_um(&reta[k + 1], conta);
        pesa(k, erro[k], custo);
        for (int i = 0; i < E; i++) conta[i] += custo[i];
        f[k] = produto(reta[k].B, conta, E);
    }
}

// H: o mesmo, para o efeito de um torque j sozinho em todos os passos seguintes.
static void curvatura_do_custo(const Reta reta[N], float H[N * N]) {
    static float efeito[N][E];
    for (int j = 0; j < N; j++) {
        memcpy(efeito[j], reta[j].B, sizeof efeito[j]);
        for (int k = j + 1; k < N; k++)
            for (int i = 0; i < E; i++) efeito[k][i] = produto(reta[k].A[i], efeito[k - 1], E);
        float conta[E] = {0}, custo[E];
        for (int k = N - 1; k >= j; k--) {
            if (k < N - 1) volta_um(&reta[k + 1], conta);
            pesa(k, efeito[k], custo);
            for (int i = 0; i < E; i++) conta[i] += custo[i];
            H[k * N + j] = H[j * N + k] = produto(reta[k].B, conta, E);
        }
        H[j * N + j] += NL_TORQUE;
    }
}

void nmpc_zera(Nmpc *m) { memset(m, 0, sizeof *m); }

// Compara o que o modelo previa com o que aconteceu. A diferença entra devagar na estimativa.
void nmpc_observa(Nmpc *m, const float estado[E]) {
    if (m->iniciado) {
        float x[E];
        memcpy(x, m->antes, sizeof x);
        anda(m, x, m->enviados[NMPC_ATRASO_MAX - NL_ATRASO], NL_PERIODO, NULL);
        float frente = (estado[VELOCIDADE] - x[VELOCIDADE]) / NL_PERIODO, gira = (estado[GIRO] - x[GIRO]) / NL_PERIODO;
        float c = NL_ML * cosf(estado[INCLINACAO]);
        m->forca = limita(m->forca + NL_APRENDE * (NL_MASSA * frente + c * gira), -NL_FORCA_MAX, NL_FORCA_MAX);
        m->momento = limita(m->momento + NL_APRENDE * (c * frente + NL_INERCIA * gira), -NL_MOMENTO_MAX, NL_MOMENTO_MAX);
    }
    memcpy(m->antes, estado, sizeof m->antes);
    m->iniciado = true;
}

// Os torques já enviados ainda não chegaram às rodas. O plano começa depois deles.
static void adianta(const Nmpc *m, float x[E]) {
    const float *caminho = m->enviados + NMPC_ATRASO_MAX - NL_ATRASO + 1;
    for (int i = 0; i < NL_ATRASO; i++) anda(m, x, caminho[i], NL_PERIODO, NULL);
}

void nmpc_planeja(Nmpc *m, const float estado[E], float velocidade, const float velocidades[N]) {
    static Reta reta[N];
    static float H[N * N], erro[N][E];
    float x[E], f[N], *u = m->torques;
    bool preso[N];

    memcpy(x, estado, sizeof x);
    adianta(m, x);

    // Torque e inclinação que deixam o robô parado com a força estimada. Sem força, os dois são zero
    float segura = -NL_RAIO * m->forca / 2, apoia = (2 * segura - m->momento) / (NL_GRAVIDADE * NL_ML);
    float alvo = velocidade * NL_ATRASO * NL_PERIODO;

    memmove(u, u + 1, (N - 1) * sizeof *u); // o plano anterior, um passo adiante, é o ponto de partida
    for (int k = 0; k < N; k++) {
        anda(m, x, u[k], NL_PASSO, &reta[k]);
        alvo += velocidades[k] * NL_PASSO;
        memcpy(erro[k], (float[]){x[POSICAO] - alvo, x[VELOCIDADE] - velocidades[k], x[INCLINACAO] - apoia, x[GIRO]},
               sizeof erro[k]);
    }
    inclinacao_do_custo(reta, erro, f);
    curvatura_do_custo(reta, H);
    // A busca quer o custo contado do torque zero, e não do plano anterior
    for (int i = 0; i < N; i++) f[i] -= NL_TORQUE * segura + produto(H + i * N, u, N) - NL_TORQUE * u[i];
    for (int i = 0; i < N; i++) preso[i] = fabsf(u[i]) >= NL_LIMITE;
    m->voltas = busca_plano(H, f, u, preso, NL_LIMITE);
}

void nmpc_enviou(Nmpc *m, float torque) {
    memmove(m->enviados, m->enviados + 1, NMPC_ATRASO_MAX * sizeof *m->enviados);
    m->enviados[NMPC_ATRASO_MAX] = torque;
}

void nmpc_preve(const Nmpc *m, const float estado[E], float previsto[N][E]) {
    float x[E];
    memcpy(x, estado, sizeof x);
    adianta(m, x);
    for (int k = 0; k < N; k++) {
        anda(m, x, m->torques[k], NL_PASSO, NULL);
        memcpy(previsto[k], x, sizeof x);
    }
}
