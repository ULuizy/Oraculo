"""O chat no terminal: a janela, os comandos dela e a conversa.

Para rodar:  iniciar.bat
"""

from app.nucleo import banco, chat, contas, internet, memoria, modelo, permissoes, servicos
from app.terminal.janela import Janela
from app.terminal.monitor import Monitor
from app.terminal.tela import Tela, mostrar_abertura

SAUDACAO = (
    "Oi, eu sou o Oráculo. Antes de tudo: como você se chama e o que você mais quer "
    "descobrir nos dados? Se preferir, já pode mandar a pergunta."
)
# o que a pessoa digita para ver a alma e a memoria do Oraculo
COMANDOS = {
    "/alma": lambda: memoria.ler(memoria.ARQUIVO_ALMA),
    "/memoria": memoria.relatorio,
}


def mostrar(comando):
    """Mostra o resultado de /alma ou /memoria."""
    try:
        print(f"\n{comando() or 'Ainda não há nada guardado.'}")
    except (banco.ErroBanco, OSError) as erro:
        print(f"\n{erro}")


def atender(pergunta, historico):
    """Responde na tela e guarda a conversa, sem deixar um erro derrubar o chat."""
    comando = COMANDOS.get(pergunta.lower())
    if comando:
        mostrar(comando)
        return
    tela = Tela()
    if contas.eh_comando(pergunta):  # nao passa pelo modelo: a senha nova nao vai para ele
        resposta = contas.tratar(pergunta)
        tela.escrever(resposta.mostrar)
        tela.encerrar()
        chat.guardar_no_historico(historico, pergunta, resposta.guardar)
        return
    try:
        chat.garantir_modelo(tela)  # ele sai da memoria depois de um tempo parado
        resposta = chat.responder(pergunta, tela, tuple(historico))
        tela.encerrar()
    except (modelo.ErroModelo, banco.ErroBanco, internet.ErroInternet) as erro:
        resposta = str(erro)
        tela.encerrar(resposta)
    except chat.ConsultaFalhou as falha:
        resposta = chat.nota_da_falha(falha)
        tela.encerrar(f"IA: {chat.CONSULTA_FALHOU}")
    except KeyboardInterrupt:  # Ctrl+C durante a resposta so interrompe ela
        resposta = chat.INTERROMPIDA
        tela.encerrar("(interrompido)")
    else:
        chat.guardar_no_historico(historico, pergunta, resposta)
        atualizar_memoria(pergunta)
        return
    # o que deu errado tambem e conversa: "por que nao?" precisa fazer sentido
    chat.guardar_no_historico(historico, pergunta, resposta)


def atualizar_memoria(pergunta):
    """Depois de responder, guarda o que a pessoa contou."""
    tela = Tela()
    try:
        tela.passo("Vendo o que vale lembrar", "aprender()")
        mudancas = memoria.aprender(pergunta)
        tela.concluir(chat.consumo_da_ia())
        # o que mudou na memoria aparece mesmo no modo quieto
        tela.detalhe("\n".join(mudancas) or "nada novo", sempre=bool(mudancas))
    except (modelo.ErroModelo, banco.ErroBanco, OSError, ValueError, KeyError,
            TypeError) as erro:
        tela.encerrar(f"Não consegui atualizar a memória: {erro}")


def ligar_servicos():
    """Liga o que estiver desligado, mostrando cada etapa."""
    tela = Tela()
    try:
        servicos.ligar(tela.passo)
        tela.encerrar()
    except OSError as erro:
        tela.encerrar(f"Não consegui ligar tudo: {erro}")


def cumprimentar(historico):
    """Na primeira conversa, o Oraculo se apresenta e puxa assunto."""
    try:
        if memoria.ja_conhece_a_pessoa():
            return
    except banco.ErroBanco as erro:
        print(f"\n{erro}")
        return
    Tela().escrever(SAUDACAO)
    print()
    # entra no historico para o modelo entender a resposta da pessoa
    historico.append({"role": "assistant", "content": SAUDACAO})


def main():
    situacao = Monitor()
    historico = []

    def preparar():
        mostrar_abertura(banco.NOME_BANCO)
        ligar_servicos()
        mostrar(permissoes.descricao)
        cumprimentar(historico)
        situacao.iniciar()  # ja vai carregando o modelo enquanto a pessoa digita

    janela = Janela(modelo.MODELO, situacao, preparar, lambda pergunta: atender(pergunta, historico))
    janela.abrir()
