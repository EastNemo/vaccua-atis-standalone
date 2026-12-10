from api.vatsim.vatsim_activity import VatsimActivity
from domain.models import PreviousRequest

class RequestsService:

    def __init__(self):
        self.__last_request_time = None
        self.__previous_requests: dict[str, PreviousRequest] = {}

        #Below time values are in seconds
        self.__minimum_request_time_same_icao = 900
        self.__minimum_request_time_different_icao_first = 10
        self.__minimum_request_time_different_icao_other = 10

        #Value in case secondary airport wasn't updated due to limitation to remove that limit from it
        self.__maximum_request_time_between = 3600

        self.__vatsim_activity = VatsimActivity()

    def check_if_request_is_reasonable(self, icao, time):
        print('Checking if request is reasonable')

        if self.__last_request_time is None:
            print('Request is reasonable, because it is first request')
            return True

        time_difference = (time - self.__last_request_time).total_seconds()

        #the airport was mentioned previously
        if icao in self.__previous_requests:
            #Now check if the icao is the same as last request or not
            for airport, previous_request in self.__previous_requests.items():
                if previous_request.time == self.__last_request_time:
                    if airport == icao:
                        print(f'Last request was for the same icao => using {self.__minimum_request_time_same_icao}s cooldown')
                        if time_difference >= self.__minimum_request_time_same_icao:
                            print('Request is reasonable')
                            return True
                        else:
                            print(f'Request is unreasonable, due to icao being the same as previous request and cooldown less than {self.__minimum_request_time_same_icao}s')
                            return False
                    else:
                        print(f'Airport is different from previous request => using {self.__minimum_request_time_different_icao_other}s cooldown')
                        if time_difference >= self.__minimum_request_time_different_icao_other:
                            print('Request is reasonable')
                            return True
                        else:
                            print(f'Request is unreasonable, due to icao being different from previous request and cooldown less than {self.__minimum_request_time_different_icao_other}s')
                            return False
            print('Either of the checks were reasonable, nor not. REQUEST UNREASONABLE WILL BE RETURNED')
            return False

        #the airport was not mentioned previously
        if time_difference >= self.__minimum_request_time_different_icao_first:
                print('Request is reasonable, airport was not mentioned previously at all')
                return True

        print(f'Request is unreasonable, due to icao being new, but cooldown was less than {self.__minimum_request_time_different_icao_first}s')
        return False

    #intended to check if last update of ATIS was commited 1-2h ago.
    def get_restricted_airports(self, current_time):
        print('Checking if there are any artificially restricted airports')
        restricted_airports = []

        for icao in list(self.__previous_requests):
            #Check if ATIS online at all => if not remove from dictionary, else check time
            if self.__vatsim_activity.is_atis_online(icao):
                previous_request = self.__previous_requests.get(icao)

                if previous_request is None:
                    continue

                if (current_time - previous_request.time).total_seconds() > self.__maximum_request_time_between:
                    print(f'Found restricted airport: {icao}')
                    restricted_airports.append(icao)
            else:
                self.__previous_requests.pop(icao)
        return restricted_airports

    #getters and setters#

    def reset_info(self):
        self.__last_request_time = None
        self.__previous_requests = {}

    def set_last_request_time(self, time_of_last_request):
        self.__last_request_time = time_of_last_request

    def add_previous_request(self, icao, time, atis):
        self.__previous_requests[icao] = PreviousRequest(time=time, atis=atis)

    @property
    def get_last_request_time(self):
        return self.__last_request_time

    def get_previous_request(self, icao):
        if not self.__previous_requests:
            print('No previous requests found...')
            return None

        previous_atis = self.__previous_requests.get(icao, None)
        print(f'Previous atis is: {previous_atis}')
        return previous_atis