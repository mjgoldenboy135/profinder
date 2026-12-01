from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from .models import UserProfile

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(write_only=True, max_length=255)
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ['email', 'password', 'full_name']

    def validate_email(self, value):
        # Store emails normalized (trimmed + lowercased) so login works regardless
        # of the casing the user types, and to avoid near-duplicate accounts.
        email = (value or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return email

    def validate_password(self, value):
        # Enforce Django's password validators (length, common/numeric checks)
        # at registration, not only on change/reset.
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def create(self, validated_data):
        full_name = validated_data.pop('full_name')
        password = validated_data.pop('password')
        user = User(
            email=validated_data['email'],
            username=validated_data['email'],
        )
        user.set_password(password)
        user.save()
        UserProfile.objects.create(user=user, full_name=full_name)
        return user


class UserProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    id = serializers.IntegerField(source='user.id', read_only=True)
    email_verified = serializers.BooleanField(source='user.email_verified', read_only=True)
    profile_picture_url = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = [
            'id', 'email', 'email_verified', 'full_name', 'profession', 'company', 'education',
            'professional_details', 'years_of_experience', 'linkedin_profile_url',
            'phone_number', 'website_url', 'website_name', 'bio', 'interests', 'profile_picture_url',
            'lat', 'lng', 'address', 'is_online', 'availability',
            'location_visibility', 'show_contact',
            'created_at', 'updated_at',
        ]

    def get_profile_picture_url(self, obj):
        return obj.get_picture_url(self.context.get('request'))


class PublicUserProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    id = serializers.IntegerField(source='user.id', read_only=True)
    email_verified = serializers.BooleanField(source='user.email_verified', read_only=True)
    profile_picture_url = serializers.SerializerMethodField()
    is_blocked = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = [
            'id', 'email', 'email_verified', 'full_name', 'profession', 'company', 'education',
            'professional_details', 'years_of_experience', 'linkedin_profile_url',
            'phone_number', 'website_url', 'website_name', 'bio', 'interests', 'profile_picture_url',
            'lat', 'lng', 'address', 'is_online', 'availability',
            'location_visibility', 'show_contact', 'is_blocked', 'created_at',
        ]

    def get_profile_picture_url(self, obj):
        return obj.get_picture_url(self.context.get('request'))

    def get_is_blocked(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        from .models import BlockedUser
        return BlockedUser.objects.filter(blocker=request.user, blocked_id=obj.user_id).exists()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Hide location if visibility is 'none'
        if instance.location_visibility == 'none':
            data['lat'] = None
            data['lng'] = None
            data['address'] = ''
        # Hide contact info (email + phone) unless the user opted in.
        if not instance.show_contact:
            data.pop('phone_number', None)
            data.pop('email', None)
        return data
