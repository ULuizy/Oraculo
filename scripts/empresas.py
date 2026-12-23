"""Cuida das empresas cadastradas. So existe aqui, no PC.

empresas.bat listar
empresas.bat renomear EMPRESA NOVO_NOME
empresas.bat desativar EMPRESA      ninguem dela consulta mais; nada e apagado

A empresa nasce junto com a conta dela (usuarios.bat convite). O banco de dados, so ela conecta: na
pagina Empresa da tela, em Banco de dados.
"""

import sys

from app.nucleo import banco, servicos
from scripts.usuarios import _executar as executar
from scripts.usuarios import numero_da_empresa


def main(argumentos):
    acao, *resto = argumentos or [""]
    minimo = {"listar": 0, "renomear": 2, "desativar": 1}
    if len(resto) < minimo.get(acao, 99):
        raise SystemExit(__doc__)
    if not servicos.banco_ligado():
        servicos.ligar_banco()
    if acao == "listar":
        for numero, nome, conectada, ativa, pessoas in executar(
                "SELECT e.id, e.nome, EXISTS (SELECT 1 FROM conexoes c WHERE c.empresa_id = e.id "
                "AND c.desconectada_em IS NULL), e.desativada_em IS NULL, "
                "(SELECT count(*) FROM usuarios u WHERE u.empresa_id = e.id) FROM empresas e ORDER BY e.id"):
            print(f"{numero}. {nome}  ({'com' if conectada else 'sem'} banco conectado, {pessoas} conta(s)"
                  f"{'' if ativa else ', desativada'})")
        return
    numero = numero_da_empresa(resto[0])
    if acao == "renomear":
        executar("UPDATE empresas SET nome = %s WHERE id = %s", (" ".join(resto[1:]), numero))
        print("Renomeada.")
    else:
        executar("UPDATE empresas SET desativada_em = now() WHERE id = %s", (numero,))
        print("Desativada. Nada foi apagado.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except banco.ErroBanco as erro:
        raise SystemExit(str(erro)) from None
