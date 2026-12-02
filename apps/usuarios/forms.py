from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.forms import BaseUserCreationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password

from .models import Usuario

CAMPOS = ["first_name", "last_name", "username", "email", "perfil"]


def _estilizar(form):
    for campo in form.fields.values():
        css = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"
        if isinstance(campo.widget, forms.CheckboxInput):
            css = "form-check-input"
        campo.widget.attrs.setdefault("class", css)


def _campo_extras():
    return forms.MultipleChoiceField(
        label="Liberar mais alguma funcionalidade para este usuário?",
        required=False,
        choices=list(Usuario.FUNCIONALIDADES.items()),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
        help_text="As funcionalidades que os perfis já incluem aparecem marcadas e bloqueadas. "
        "As demais só valem para este usuário.",
    )


def _campo_perfis_adicionais():
    return forms.MultipleChoiceField(
        label="Perfis adicionais",
        required=False,
        choices=Usuario.Perfil.atribuiveis,  # sem (): reavaliado a cada uso; Aluno só aparece se habilitado
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
        help_text="Use quando a pessoa exerce mais de uma função. As funcionalidades de todos os perfis se somam.",
    )


def _base_por_perfil():
    """{perfil: [funcionalidades já incluídas]} — usado na tela para marcar/bloquear ao trocar de perfil.

    Com perfis adicionais, a tela deve somar (união) a base do perfil principal com a de cada perfil marcado.
    """
    return {
        perfil.value: sorted(c for c in Usuario.FUNCIONALIDADES_DO_PERFIL.get(perfil, set()) if c in Usuario.FUNCIONALIDADES)
        for perfil in Usuario.Perfil
    }


def _extras_efetivos(perfis, escolhidas):
    """Guarda só o que os perfis NÃO incluem (o resto seria redundante e sumiria ao trocar de perfil)."""
    base = set()
    for p in perfis:
        base |= Usuario.FUNCIONALIDADES_DO_PERFIL.get(p, set())
    escolhidas = set(escolhidas or [])
    return [c for c in Usuario.FUNCIONALIDADES if c in escolhidas and c not in base]


def _perfis_adicionais_limpos(perfil, escolhidos):
    """Sem repetir o perfil principal e na ordem de Usuario.Perfil."""
    escolhidos = set(escolhidos or [])
    return [p.value for p in Usuario.Perfil if p.value in escolhidos and p.value != perfil]


class UsuarioCriarForm(forms.ModelForm):
    """Cadastro feito pelo administrador, com senha provisória (a pessoa cria a própria no primeiro acesso)."""

    password1 = forms.CharField(
        label="Senha provisória", min_length=4,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Provisória: a pessoa vai criar a própria senha no primeiro acesso.",
    )
    password2 = forms.CharField(
        label="Confirmação de senha",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    perfis_adicionais = _campo_perfis_adicionais()
    permissoes_extras = _campo_extras()

    class Meta:
        model = Usuario
        fields = CAMPOS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["username"].help_text = "Usado para entrar no sistema. Sem espaços."
        self.fields["perfil"].label = "Perfil principal"
        self.fields["perfil"].choices = Usuario.Perfil.atribuiveis()
        self.base_por_perfil = _base_por_perfil()
        _estilizar(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email=email).exists():
            raise forms.ValidationError("Já existe um usuário com este e-mail.")
        return email

    def clean_password2(self):
        senha1 = self.cleaned_data.get("password1")
        senha2 = self.cleaned_data.get("password2")
        if senha1 and senha2 and senha1 != senha2:
            raise forms.ValidationError("As duas senhas não são iguais.")
        return senha2

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.set_password(self.cleaned_data["password1"])
        usuario.perfis_adicionais = _perfis_adicionais_limpos(usuario.perfil, self.cleaned_data.get("perfis_adicionais"))
        usuario.permissoes_extras = _extras_efetivos(usuario.perfis, self.cleaned_data.get("permissoes_extras"))
        usuario.precisa_trocar_senha = True  # a senha inicial é provisória: a pessoa cria a própria ao entrar
        if commit:
            usuario.save()
            if hasattr(self, "save_m2m"):
                self.save_m2m()
        return usuario


class UsuarioEditarForm(forms.ModelForm):
    nova_senha = forms.CharField(
        label="Nova senha (opcional)", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Deixe em branco para manter a senha atual. Se você definir uma senha, "
        "a pessoa será pedida a criar a própria no próximo acesso.",
    )
    perfis_adicionais = _campo_perfis_adicionais()
    permissoes_extras = _campo_extras()

    class Meta:
        model = Usuario
        fields = ["first_name", "last_name", "email", "perfil", "is_active"]
        labels = {"is_active": "Pode entrar no sistema (ativo)", "perfil": "Perfil principal"}

    def __init__(self, *args, usuario_logado=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario_logado = usuario_logado
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["perfil"].choices = Usuario.Perfil.atribuiveis()
        self.initial["perfis_adicionais"] = list(self.instance.perfis_adicionais or [])
        self.initial["permissoes_extras"] = list(self.instance.permissoes_extras or [])
        self.base_por_perfil = _base_por_perfil()
        _estilizar(self)
        # O administrador não pode tirar o próprio acesso nem mudar os próprios perfis (evita se trancar fora).
        if usuario_logado is not None and usuario_logado.pk == self.instance.pk:
            for nome in ("perfil", "perfis_adicionais", "is_active"):
                self.fields[nome].disabled = True
                self.fields[nome].help_text = "Você não pode alterar isto na sua própria conta."
        if self.instance.is_superuser:
            for nome in ("perfil", "perfis_adicionais"):
                self.fields[nome].disabled = True
            self.fields["perfil"].help_text = "Superusuário é sempre Administrador."

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Já existe um usuário com este e-mail.")
        return email

    def clean_nova_senha(self):
        senha = self.cleaned_data.get("nova_senha")
        if senha and len(senha) < 4:
            raise forms.ValidationError("A senha precisa ter pelo menos 4 caracteres.")
        return senha

    def save(self, commit=True):
        usuario = super().save(commit=False)
        if self.cleaned_data.get("nova_senha"):
            usuario.set_password(self.cleaned_data["nova_senha"])
            # senha definida pelo administrador para OUTRA pessoa é provisória; na própria conta, não
            if self.usuario_logado is None or self.usuario_logado.pk != usuario.pk:
                usuario.precisa_trocar_senha = True
        usuario.perfis_adicionais = _perfis_adicionais_limpos(usuario.perfil, self.cleaned_data.get("perfis_adicionais"))
        usuario.permissoes_extras = _extras_efetivos(usuario.perfis, self.cleaned_data.get("permissoes_extras"))
        if commit:
            usuario.save()
        return usuario


class SenhaForm(PasswordChangeForm):
    """A própria pessoa troca a senha (pede a atual e confere a nova)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Senha atual"
        self.fields["new_password1"].label = "Nova senha"
        self.fields["new_password2"].label = "Repita a nova senha"
        _estilizar(self)

    def clean_new_password1(self):
        nova = self.cleaned_data["new_password1"]
        if self.user.check_password(nova):
            raise forms.ValidationError("A nova senha precisa ser diferente da atual.")
        return nova