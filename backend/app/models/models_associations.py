from app import db
import os
import re

from app.models.models_utilisateurs import Utilisateur
from app.models.models_media import ElementMedia

from config import Config


class Association(db.Model):
    __tablename__ = "associations_association"
    # ID de l'association
    id = db.Column(db.Integer, primary_key=True)

    # Éléments ajoutés à la création de l'association — Modifiables par les membres de l'association
    nom = db.Column(db.String(1000), nullable=False)
    nom_dossier = db.Column(db.String(1000), nullable=False)
    description = db.Column(db.Text, nullable=True)
    logo_id = db.Column(db.Integer, db.ForeignKey("media_element.id", use_alter=True), nullable=True)
    banniere_id = db.Column(
        db.Integer, db.ForeignKey("media_element.id", use_alter=True), nullable=True
    )  # banniere de l'asso
    a_cacher_aux_nouveaux = db.Column(db.Boolean, nullable=False)

    logo_media = db.relationship("ElementMedia", foreign_keys=[logo_id], post_update=True)
    banniere_media = db.relationship("ElementMedia", foreign_keys=[banniere_id], post_update=True)

    # Les publications de l'asso
    publications = db.relationship("Publication", back_populates="association")
    # Les événements de l'asso
    evenements = db.relationship("Evenement", back_populates="association")
    # Mandats de l'asso
    mandats = db.relationship("AssociationMandat", back_populates="association")

    type_association = db.Column(db.String(1000), nullable=True)
    ordre_importance = db.Column(db.Integer, nullable=True)

    # Affichage d'une tab election sur la page du portail
    modules = db.Column(db.JSON, nullable=False)

    def __init__(
        self,
        nom: str,
        ordre_importance: int,
        description: str = None,
        type_association: str = None,
        a_cacher_aux_nouveaux: bool = False,
        modules: list = None,
    ):
        """
        Crée une nouvelle association
        """
        self.nom = nom
        self.description = description
        self.type_association = type_association
        self.ordre_importance = ordre_importance
        self.a_cacher_aux_nouveaux = a_cacher_aux_nouveaux
        self.modules = modules or ["Info", "Membres", "Events", "Posts", "Media"]

        # Créer un dossier pour l'association
        self.create_association_folder()

    def __repr__(self):
        """
        Methode optionnelle, mais utile pour deboguer et afficher l'association.
        """
        return f"<Association {self.nom}>"

    def update(self, nom: str = None, description: str = None):
        """
        Modifie les valeurs d'une association, puis met a jour la base de donnee.

        Les formats a respecter sont listes si apres. Cette doumentation fait autorite
        quant au format que doit avoir la class association

        /!\\ Sauf exceptions la table association n'est pas vouee a etre modifiee a la main.
        Cette fonction sera utilisee au sein de fonctions bien precises.

        ----------------------
        - nom : str
            Nom de l'association, peut contenir des accents et des caracteres speciaux.
        - description : str
            Description de l'association, peut contenir des accents et des caracteres speciaux
            ainsi que des sauts de ligne et des informations de mise en page HTML.
        - publications : liste d'objets Publication
            Liste des publications de l'association

        - type_association : str
            Type de l'association, doit etre un des types suivants :
            {'loi 1901','club BDE','club BDS','club BDA','autre'}
        - ordre_importance : int
            Ordre d'importance de l'association, doit etre un entier positif (vaut par défaut l'id de l'association)
        - a_cacher_aux_nouveaux : bool
            Est-ce que l'association doit être cachée aux non-baptisés.
        """

        if nom is not None:
            self.nom = nom
        if description is not None:
            self.description = description

    def to_dict(self):
        return {
            "id": self.id,
            "nom_dossier": self.nom_dossier,
            "nom": self.nom,
            "img": self.get_photo_file(),
            "ordre_importance": self.ordre_importance,
            "banniere_path": self.get_banniere_file(),
            "description": self.description,
            "modules": self.modules,
            "mandats": [{"id": m.id, "actuel": m.actuel, "position": m.position} for m in self.mandats],
        }

    def get_photo_file(self):
        actuel_mandat = next((m for m in self.mandats if m.actuel), None)
        if actuel_mandat and actuel_mandat.logo_id:
            media = db.session.get(ElementMedia, actuel_mandat.logo_id)
            return media.file_path if media else None
        return None

    def get_banniere_file(self):
        actuel_mandat = next((m for m in self.mandats if m.actuel), None)
        if actuel_mandat and actuel_mandat.banniere_id:
            media = db.session.get(ElementMedia, actuel_mandat.banniere_id)
            return media.file_path if media else None
        return None

    def create_association_folder(self):
        """
        Crée un dossier pour l'association
        """
        # nettoyer le nom de l'association en ne gardant que les caractères alphanumériques en minuscule
        nom_dossier = re.sub(r"\W+", "", self.nom).lower()
        self.nom_dossier = nom_dossier
        try:
            os.mkdir(os.path.join(Config.UPLOAD_BASE_FOLDER, "associations", nom_dossier))
        except (FileNotFoundError, FileExistsError):
            print(f"dossier {nom_dossier} déjà créé !")


class AssociationMandat(db.Model):
    __tablename__ = "associations_mandat"
    id = db.Column(db.Integer, primary_key=True)

    nom = db.Column(db.String(1000), nullable=False)
    position = db.Column(db.Integer, nullable=False)
    actuel = db.Column(db.Boolean, nullable=False)

    # Association
    association_id = db.Column(db.Integer, db.ForeignKey("associations_association.id"))
    association = db.relationship("Association", back_populates="mandats")

    # Membres
    membres = db.relationship("AssociationMembre", back_populates="mandat")

    # Media du mandat
    media = db.relationship("ElementMedia", back_populates="mandat", foreign_keys="ElementMedia.mandat_id")

    # Logo et bannière du mandat
    logo_id = db.Column(db.Integer, db.ForeignKey("media_element.id", use_alter=True), nullable=True)
    banniere_id = db.Column(db.Integer, db.ForeignKey("media_element.id", use_alter=True), nullable=True)
    logo_media = db.relationship("ElementMedia", foreign_keys=[logo_id], post_update=True)
    banniere_media = db.relationship("ElementMedia", foreign_keys=[banniere_id], post_update=True)

    def __init__(self, asso: Association, nom: str, position: int = 0, actuel: bool = False):
        self.nom = nom
        self.association = asso
        self.position = position
        self.actuel = actuel

    def get_logo_file(self):
        if self.logo_id is None:
            return None
        media = db.session.get(ElementMedia, self.logo_id)
        return media.file_path if media else None

    def get_banniere_file(self):
        if self.banniere_id is None:
            return None
        media = db.session.get(ElementMedia, self.banniere_id)
        return media.file_path if media else None

    def to_dict(self):
        return {
            "membres": [m.to_dict() for m in self.membres],
            "media": [m.to_dict() for m in self.media if not m.cache],
            "position": self.position,
            "nom": self.nom,
            "actuel": self.actuel,
            "id": self.id,
            "logo": self.get_logo_file(),
            "banniere": self.get_banniere_file(),
            "logo_id": self.logo_id,
            "banniere_id": self.banniere_id,
        }


class AssociationMembre(db.Model):
    __tablename__ = "associations_membre"
    utilisateur_id = db.Column(db.Integer, db.ForeignKey("utilisateurs_utilisateur.id"), primary_key=True)
    mandat_id = db.Column(db.Integer, db.ForeignKey("associations_mandat.id"), primary_key=True)

    role = db.Column(db.String(1000), nullable=True)
    position = db.Column(db.Integer, nullable=True)
    ordre = db.Column(db.Integer, nullable=True, default=0)
    admin = db.Column(db.Boolean, nullable=False, default=False)

    utilisateur = db.relationship("Utilisateur", back_populates="associations")
    mandat = db.relationship("AssociationMandat", back_populates="membres")

    def __init__(self, utilisateur: Utilisateur, mandat: AssociationMandat, role: str = "", position: int = 0):
        self.utilisateur = utilisateur
        self.mandat = mandat
        self.role = role
        self.position = position

    def __repr__(self):
        return f"<AssociationMembre utilisateur_id={self.utilisateur_id} mandat_id={self.mandat_id}>"

    def to_dict(self):
        return {
            "prenom": self.utilisateur.prenom,
            "nom": self.utilisateur.nom,
            "id": self.utilisateur.id,
            "role": self.role,
            "position": self.position,
            "photo": self.utilisateur.get_photo_file(),
            "admin": self.admin,
        }
