"""Os tipos de banco que uma empresa pode conectar. Tipo novo: crie o arquivo dele e ponha em TIPOS."""

from app.nucleo.conectores.base import Destino, ErroBanco, ErroDeConexao, ErroDeConsulta
from app.nucleo.conectores.mysql import MySQL
from app.nucleo.conectores.postgres import Postgres
from app.nucleo.conectores.sqlserver import SQLServer

TIPOS = {"postgresql": Postgres(), "mysql": MySQL(), "sqlserver": SQLServer()}
